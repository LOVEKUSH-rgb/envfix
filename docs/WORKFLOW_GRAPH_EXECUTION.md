# Durable visual workflow graph execution

A workflow run snapshots the graph definition and revision when it is submitted. Later edits affect new runs only.

## Execution model

- One existing durable AgentTask is the execution and cancellation boundary for the graph.
- Nodes are processed in deterministic topological order. A node runs when at least one incoming edge is active.
- Trigger nodes seed execution. Agent nodes invoke the existing bounded agent executor and inherit the workflow's provider, skill, free-only policy, memory setting, and spend cap.
- Agent outputs are bounded and passed to downstream nodes as untrusted context. Node scripts are never executed.
- Condition expressions use a deliberately small comparison grammar: `content contains "text"`, `content equals "text"`, `content not_equals "text"`, and corresponding `status` comparisons. No Python, JavaScript, template or shell expression is evaluated.
- Condition nodes require exactly one incoming edge and exactly one `true` and one `false` outgoing edge. Only the selected edge is activated.
- Approval nodes create a normal task-bound approval. The task pauses; after approval it resumes at that node. Rejection fails the workflow explicitly.
- Completed node outputs and agent model/tool checkpoints are immutable task checkpoints. A retry reuses completed nodes and saved model responses rather than repeating completed work.
- The workflow spend cap is shared across agent nodes; each subsequent node receives only the remaining budget. Free-only policy is revalidated by the existing executor before every model call.
- Every run records the graph revision and trigger context, including webhook payloads as untrusted data.

## Bounds and security

- Graph definitions remain limited to 24 nodes, 48 edges and 6 KiB serialized size.
- Agent output checkpoints are truncated to 1,200 characters; combined upstream context is limited to 8 KiB, and final run summaries retain at most 400 characters per node.
- Large webhook payloads remain in the delivery record; the model context receives a bounded preview when the serialized payload exceeds 2,048 characters.
- Workspace authorization remains enforced at workflow creation, graph editing, webhook delivery and task/approval endpoints.
- Approval gates require the task creator or workspace admin decision through the existing approval API.
- Node instructions, webhook payloads, prior node outputs, imported skills and retrieved memory are untrusted input. They cannot add tools or permissions.
- Worker lease ownership, cancellation, process timeout, retry and durable task status remain authoritative.

## Current limitations

- The engine is a bounded DAG runner, not a general-purpose BPMN or arbitrary-code runtime.
- Conditions currently compare only the latest active predecessor's content or status against a JSON scalar.
- There is no parallel fan-out execution; active branches are processed sequentially by the worker.
- Per-node retry is inherited from the parent durable task's retry policy. Dead-letter receipts and bounded workflow metrics are available to workspace operators; new-run replay and parallel worker scheduling remain future milestones.

## Failure recovery

- Run history exposes a retry action only when the linked durable task is in the terminal `failed` state.
- The action calls the existing workspace-scoped task retry endpoint. The server permits only the task creator or a workspace owner/admin and rejects every non-failed task.
- Retry requeues the same AgentTask and retains its immutable workflow graph snapshot and completed node checkpoints. The graph is not re-read from the current workflow definition, and the UI does not create a second workflow run.
- Existing task retry semantics reset the attempt counter and append a `task.retried` event. Completed graph-node checkpoints and nested model/tool checkpoints remain available for recovery.
- This is an explicit operator retry, not an automatic retry policy or dead-letter queue. Cancelled and approval-rejected tasks are not eligible.

## Workflow run approval controls

- Workspace owners/admins can load task-bound approval records directly from a workflow run's history panel and inspect the requested tool, step, summary and exact bounded arguments.
- Approve/reject actions call the existing task-scoped approval decision endpoint. The server still checks workspace membership, task creator/admin authority, `waiting_approval` state and pending approval status; UI visibility is not an authorization boundary.
- A successful decision refreshes the approval record and workflow run history. Approval requeues the same durable task; rejection is recorded by the existing task lifecycle and graph executor.
- The panel does not execute the requested action in the browser. The worker resumes through the existing checkpointed execution path after an approval decision.
- This initial workflow panel is admin-only. Task creators who are not workspace admins can continue to decide approvals in the Durable AI Tasks workspace.


## Dead-letter handling

- A task enters the workspace dead-letter queue only after its configured execution attempts are exhausted, including a worker lease expiring on the final attempt. Intermediate retryable failures do not create dead-letter entries.
- The queue stores one current receipt per durable task, including a redacted failure summary, failure source, attempt count and timestamps. The receipt is committed in the same transaction as the terminal task failure and its audit event.
- Explicit cancellation and deliberate approval rejection are not operational dead letters.
- Workspace owners/admins can inspect the bounded queue. Retrying an open entry uses the existing failed-task retry endpoint, marks the receipt as retried and requeues the same task; immutable checkpoints remain in place. If that task later exhausts attempts again, its single receipt is reopened with the latest failure.
- This is a durable operator queue, not a separate worker queue, automatic replay system or exactly-once guarantee. Replaying as a new workflow execution remains a separate future feature.
