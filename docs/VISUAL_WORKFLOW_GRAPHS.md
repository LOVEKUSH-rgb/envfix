# Visual workflow graph definitions

The graph editor stores a versioned definition for a reusable agent workflow. This milestone does not execute graph nodes: existing manual, schedule and webhook invocations continue to enqueue the current single-goal durable AgentTask. The editor explicitly discloses this boundary.

## Definition contract

- Graph format version: `1`.
- At most 24 nodes and 48 directed edges.
- Exactly one trigger node: `trigger.manual`, `trigger.schedule`, or `trigger.webhook`.
- At least one `agent.execute` node; optional `condition` and `approval` nodes.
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

## Not included

Graph execution, conditional branch evaluation, per-node durable checkpoints, node-level retries, cancellation propagation, replay, metrics and dead-letter queues require a separate execution-engine milestone. A saved graph is not yet the execution plan for current runs.
