# Recurring agent workflow schedules

Recurring schedules run an existing reusable workflow at a fixed interval. They do not introduce a second execution engine: each occurrence becomes a normal durable AgentTask and retains provider, skill, workspace-role, budget, free-only, lease, checkpoint, cancellation and audit enforcement.

## Limits and controls

- One schedule per workflow.
- Interval is bounded from 15 minutes through 30 days (43,200 minutes).
- Only workspace owners and admins can create, update, pause or remove schedules.
- Any workspace member can inspect schedule metadata through the workflow API.
- Disabling a workflow automatically pauses its schedule. Re-enabling the workflow does not silently reactivate it; an admin must explicitly enable the schedule again.
- Saving or changing an interval resets the next run to now plus the selected interval.
- A paused schedule remains stored and can be resumed. Removing a schedule deletes its future recurrence; already-created runs remain in run history.
- The worker checks due schedules during its normal polling loop. Missed intervals are coalesced into one occurrence; the next occurrence is scheduled from the current processing time rather than creating a burst of historical runs.

## Durability and execution

The scheduler claims an occurrence by conditionally advancing next_run_at and inserting a uniquely keyed workflow run in the same database transaction. This prevents two workers from claiming the same occurrence. Pending submitting records are retried using a deterministic AgentTask idempotency key, so a process restart between run creation and task linkage does not create duplicate tasks. Execution itself remains on the existing durable agent worker.

A schedule submission failure is recorded as a failed workflow run for operator review; it is not silently retried forever. Correct the provider/skill configuration and use a future scheduled occurrence or a manual run.

## API

- GET /api/workspaces/{workspace_id}/workflows/{workflow_id}/schedule
- PUT /api/workspaces/{workspace_id}/workflows/{workflow_id}/schedule with { "interval_minutes": 60, "enabled": true }
- DELETE /api/workspaces/{workspace_id}/workflows/{workflow_id}/schedule

Webhook triggers and visual graph execution are not part of this milestone.
