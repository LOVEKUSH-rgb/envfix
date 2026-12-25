# Visual workflow graph definitions

The graph editor stores a versioned definition for a reusable agent workflow. Manual, scheduled and authenticated webhook invocations snapshot that definition and enqueue one durable AgentTask which executes its bounded DAG. See WORKFLOW_GRAPH_EXECUTION.md for node semantics and recovery.

## Definition contract

- Graph format version: `1`.
- At most 24 nodes and 48 directed edges.
- Exactly one trigger node: `trigger.manual`, `trigger.schedule`, or `trigger.webhook`.
- At least one `agent.execute` node; optional `condition` and `approval` nodes.
- Condition nodes use `content|status` with `contains|equals|not_equals` and a JSON scalar; each requires one incoming edge and exactly one `true` and one `false` outgoing edge.
- Node IDs are unique safe identifiers. Labels and scalar config values are bounded.
- Edges must connect existing distinct nodes, cannot point into triggers, and cannot be duplicated.
- The graph must be acyclic and every node must be reachable from its trigger.
- Imported/model-authored node content is inert configuration; this editor does not execute scripts or grant capabilities.

## API

- `GET /api/workspaces/{workspace_id}/workflows/{workflow_id}/graph` returns the graph and its revision.
- `PUT /api/workspaces/{workspace_id}/workflows/{workflow_id}/graph` accepts a graph and expected revision.
- Only workspace owners/admins may save. Workspace members may read.
- A stale revision returns HTTP 409; the client must reload before overwriting a newer graph.
- Existing workflows without a saved graph receive a default manual-trigger → agent-step graph.
- Each new run stores the graph JSON and revision in its durable task context so later edits cannot change an in-flight run.

## Execution behavior

- Nodes execute in deterministic topological order; a node runs when at least one incoming edge is active.
- Agent nodes reuse the bounded agent executor and the workflow's provider, skill, free-only and spend policies.
- Conditions activate only the matching labelled branch; no dynamic code is evaluated.
- Approval nodes pause the parent task and resume after the existing task-bound approval endpoint records a decision.
- Completed node outputs and nested agent checkpoints are durable and reused after worker retry or lease recovery.
- All triggers snapshot the same validated graph contract at enqueue time.

Parallel fan-out, dead-letter queues, replay UI, metrics and distributed execution remain future work.
