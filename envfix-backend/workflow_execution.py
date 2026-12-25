"""Durable, bounded execution for saved visual workflow graphs."""
import json
from collections import defaultdict, deque

import models
from execution_runtime import list_step_checkpoints, save_step_checkpoint
from task_lifecycle_routes import assert_task_not_cancelled
from workflow_graph import evaluate_condition, validate_graph


def _ordered_nodes(graph):
    nodes = {node["id"]: node for node in graph["nodes"]}
    outgoing = defaultdict(list)
    indegree = {node_id: 0 for node_id in nodes}
    for edge in graph["edges"]:
        outgoing[edge["source"]].append(edge)
        indegree[edge["target"]] += 1
    queue = deque(node_id for node_id in nodes if indegree[node_id] == 0)
    result = []
    while queue:
        node_id = queue.popleft()
        result.append(nodes[node_id])
        for edge in outgoing[node_id]:
            indegree[edge["target"]] -= 1
            if indegree[edge["target"]] == 0:
                queue.append(edge["target"])
    if len(result) != len(nodes):
        raise ValueError("Workflow graph contains a cycle")
    return result, outgoing


def _bounded_output(result):
    content = result.get("content", "")
    content = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
    return {
        "content": content[:1200],
        "status": "completed",
        "provider": str(result.get("provider") or "")[:40],
        "model": str(result.get("model") or "")[:120],
        "usage": {
            "prompt_tokens": max(0, int(usage.get("prompt_tokens") or 0)),
            "completion_tokens": max(0, int(usage.get("completion_tokens") or 0)),
            "total_tokens": max(0, int(usage.get("total_tokens") or 0)),
            "estimated_cost_usd": usage.get("estimated_cost_usd")
            if isinstance(usage.get("estimated_cost_usd"), (int, float)) else None,
        },
    }


def execute_workflow_graph(task_input, db, graph, execute_agent_node):
    """Execute a saved DAG inside one leased AgentTask; checkpoints make retries resumable."""
    task_id = task_input.get("id")
    worker_id = task_input.get("worker_id")
    if not task_id or not worker_id:
        raise ValueError("Graph execution requires a persisted task and active worker lease")
    graph = validate_graph(graph)
    checkpoints = {item.step_key: item.output_json for item in list_step_checkpoints(db, task_id)}
    if "agent.final" in checkpoints:
        return checkpoints["agent.final"]

    ordered, outgoing = _ordered_nodes(graph)
    outputs = {}
    active_edges = set()
    node_results = []
    total_prompt = total_completion = 0
    original_budget = task_input.get("budget_limit_usd")

    for index, node in enumerate(ordered):
        assert_task_not_cancelled(db, task_id)
        node_id, kind = node["id"], node["type"]
        key = f"graph.node.{node_id}.result"
        saved = checkpoints.get(key)
        if saved is not None:
            status = saved.get("status")
            if status == "completed":
                outputs[node_id] = saved.get("output") or {}
                branch = saved.get("branch")
                for edge in outgoing[node_id]:
                    if branch is None or edge.get("label") == branch:
                        active_edges.add((edge["source"], edge["target"]))
            node_results.append({"id": node_id, "label": node["label"], "status": status})
            usage = (saved.get("output") or {}).get("usage") or {}
            total_prompt += int(usage.get("prompt_tokens") or 0)
            total_completion += int(usage.get("completion_tokens") or 0)
            continue

        incoming = [edge for edge in graph["edges"] if edge["target"] == node_id]
        active_incoming = [edge for edge in incoming if (edge["source"], edge["target"]) in active_edges]
        if kind.startswith("trigger."):
            output = {"trigger": (task_input.get("context") or {}).get("trigger", "manual")}
            checkpoint = {"status": "completed", "output": output}
        elif not active_incoming:
            checkpoint = {"status": "skipped", "output": {}}
            save_step_checkpoint(db, task_id, worker_id, key, index, checkpoint)
            checkpoints[key] = checkpoint
            node_results.append({"id": node_id, "label": node["label"], "status": "skipped"})
            continue
        elif kind == "agent.execute":
            context = task_input.get("context") if isinstance(task_input.get("context"), dict) else {}
            upstream = {edge["source"]: outputs.get(edge["source"], {}) for edge in active_incoming}
            encoded_upstream = json.dumps(upstream, ensure_ascii=False, allow_nan=False)
            if len(encoded_upstream.encode("utf-8")) > 8192:
                raise ValueError("Workflow upstream outputs exceed the 8 KB context limit")
            node_input = dict(task_input)
            node_input["title"] = node["label"][:160]
            instruction = node["config"].get("instruction")
            node_input["goal"] = instruction.strip() if isinstance(instruction, str) and instruction.strip() and instruction.strip() != "Execute the saved workflow goal." else task_input["goal"]
            node_context = dict(context)
            node_context.pop("workflow_graph", None)
            node_context.pop("workflow_graph_run", None)
            node_context.pop("workflow_graph_revision", None)
            webhook_event = node_context.get("webhook_event")
            if isinstance(webhook_event, dict) and "payload" in webhook_event:
                encoded_payload = json.dumps(webhook_event.get("payload"), ensure_ascii=False)
                if len(encoded_payload) > 2048:
                    node_context["webhook_event"] = {
                        "id": str(webhook_event.get("id") or "")[:80],
                        "type": str(webhook_event.get("type") or "")[:120],
                        "payload_preview": encoded_payload[:2048],
                        "payload_truncated": True,
                    }
            node_context["workflow_node"] = {"id": node_id, "label": node["label"]}
            node_context["workflow_outputs"] = upstream
            node_input["context"] = node_context
            if original_budget is not None:
                prior_costs = [(value.get("usage") or {}).get("estimated_cost_usd") for value in outputs.values() if "usage" in value]
                if any(not isinstance(cost, (int, float)) for cost in prior_costs):
                    raise ValueError("Workflow graph cannot enforce its shared spend cap because a prior node cost is unknown")
                spent = sum(float(cost) for cost in prior_costs)
                remaining = float(original_budget) - spent
                if remaining <= 0:
                    raise ValueError("Workflow graph reached its shared spend cap before this agent node")
                node_input["budget_limit_usd"] = remaining
            db.add(models.AgentTaskEvent(
                task_id=task_id, actor_user_id=task_input.get("created_by_user_id"),
                event_type="workflow.node_started", message="Workflow agent node started.",
                payload={"node_id": node_id, "node_label": node["label"]},
            ))
            db.commit()
            result = execute_agent_node(node_input, db, checkpoint_prefix=f"graph.{node_id}.")
            if result.get("__task_status") in {"waiting_approval", "failed"}:
                return result
            output = _bounded_output(result)
            checkpoint = {"status": "completed", "output": output}
            total_prompt += output["usage"]["prompt_tokens"]
            total_completion += output["usage"]["completion_tokens"]
        elif kind == "condition":
            source = outputs.get(active_incoming[-1]["source"], {})
            matched = evaluate_condition(node["config"]["expression"], source)
            branch = "true" if matched else "false"
            checkpoint = {"status": "completed", "output": {"matched": matched}, "branch": branch}
        elif kind == "approval":
            step_key = f"graph.node.{node_id}.approval"
            approval = db.query(models.AgentTaskApproval).filter_by(
                task_id=task_id, step_key=step_key, workspace_id=task_input["workspace_id"]
            ).first()
            if approval is None:
                import uuid
                summary = node["config"].get("summary")
                summary = summary.strip() if isinstance(summary, str) and summary.strip() else node["label"]
                approval = models.AgentTaskApproval(
                    id=str(uuid.uuid4()), task_id=task_id, workspace_id=task_input["workspace_id"],
                    step_key=step_key, tool_name="workflow.graph.approval",
                    arguments_json={"workflow_id": (task_input.get("context") or {}).get("workflow_id"), "node_id": node_id},
                    summary=summary[:500], status="pending",
                    requested_by_user_id=task_input.get("created_by_user_id"),
                )
                db.add(approval)
                db.add(models.AgentTaskEvent(
                    task_id=task_id, actor_user_id=task_input.get("created_by_user_id"),
                    event_type="approval.requested", message="Workflow graph is paused at a human approval gate.",
                    payload={"approval_id": approval.id, "node_id": node_id, "step_key": step_key},
                ))
                db.commit()
                return {"__task_status": "waiting_approval", "approval_id": approval.id}
            if approval.status == "pending":
                return {"__task_status": "waiting_approval", "approval_id": approval.id}
            if approval.status == "rejected":
                return {"__task_status": "failed", "error_summary": "Workflow stopped because an approval gate was rejected."}
            checkpoint = {"status": "completed", "output": {"approval_id": approval.id, "decision": "approved"}}
        else:
            raise ValueError(f"Unsupported workflow node type: {kind}")

        save_step_checkpoint(db, task_id, worker_id, key, index, checkpoint)
        checkpoints[key] = checkpoint
        if checkpoint["status"] == "completed":
            outputs[node_id] = checkpoint.get("output") or {}
            branch = checkpoint.get("branch")
            for edge in outgoing[node_id]:
                if branch is None or edge.get("label") == branch:
                    active_edges.add((edge["source"], edge["target"]))
        node_results.append({"id": node_id, "label": node["label"], "status": checkpoint["status"]})

    node_costs = [(value.get("usage") or {}).get("estimated_cost_usd") for value in outputs.values() if "usage" in value]
    estimated_cost = sum(float(cost) for cost in node_costs) if all(isinstance(cost, (int, float)) for cost in node_costs) else None
    result = {
        "content": "Workflow graph completed successfully.",
        "workflow_graph": {
            "version": graph["version"],
            "revision": (task_input.get("context") or {}).get("workflow_graph_revision", 1),
            "nodes": [{"id": item["id"], "label": item["label"], "status": item["status"],
                       "output": {**outputs.get(item["id"], {}), "content": str(outputs.get(item["id"], {}).get("content", ""))[:400]}} for item in node_results],
        },
        "usage": {"prompt_tokens": total_prompt, "completion_tokens": total_completion,
                  "total_tokens": total_prompt + total_completion,
                  "estimated_cost_usd": estimated_cost},
    }
    save_step_checkpoint(db, task_id, worker_id, "agent.final", 100, result)
    return result
