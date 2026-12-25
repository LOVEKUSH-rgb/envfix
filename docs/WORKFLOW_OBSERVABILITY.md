# Workflow observability

The Workflows page presents a bounded operational summary for each saved workflow using the existing durable execution records.

## Metrics API

- `GET /api/workspaces/{workspace_id}/workflows/{workflow_id}/metrics?days=30`
- Any member of the workspace may inspect metrics for a workflow in that workspace. Membership and workflow ownership are checked by the API.
- `days` is bounded from 1 to 90; the default is 30.
- The endpoint returns total runs in the window and aggregates from at most the latest 500 runs. `sampled_runs` and `truncated` make that bound explicit.
- Status counts, terminal success rate, average task execution duration, attempt totals, task event-type counts and open dead-letter count are included.
- Success rate is succeeded / (succeeded + failed + cancelled); active and queued runs are not part of its denominator.
- Average duration uses tasks with both `started_at` and `completed_at` timestamps.
- Event aggregation exposes only event type and count. It never returns event payloads, prompts, model output or credentials.
- Dead-letter totals count open receipts linked to the sampled workflow tasks.

The metrics are derived on demand from `AgentWorkflowRun`, `AgentTask`, `AgentTaskEvent` and `AgentTaskDeadLetter`. No new persistence layer, migration, or second source of truth is introduced.

## UI behavior

- Metrics refresh when the selected workflow or time window changes and every five seconds while the Workflows page is visible.
- The existing run history remains the detailed task timeline. Approval decisions and retry continue to use their existing task-scoped endpoints.
- Metrics are operational indicators only. They do not report provider quota, imply exactly-once execution, or replace provider billing records.
