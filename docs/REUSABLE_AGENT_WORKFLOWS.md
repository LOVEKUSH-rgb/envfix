# Reusable agent workflows (v1)

Workflow definitions are workspace-shared, owner/admin-managed templates for repeatable durable agent tasks.

- A workflow pins an enabled provider connection, optional enabled skill version, model override, free-only policy, optional spend cap, step limit, orchestration and explicit memory toggle.
- Manual runs create ordinary durable `AgentTask` records. Existing worker lease, child-process timeout, cancellation, checkpoints, approvals, free-only model revalidation and audit behavior remain authoritative.
- Each invocation has a durable workflow-run record and a client idempotency key. Retrying the same key returns the original run/task instead of enqueuing duplicate work.
- Run history links to the underlying task status, result, error and execution events.
- Workflow creation, editing, disabling and invocation require workspace owner/admin. Members may inspect shared definitions and run history only.
- v1 supports manual invocation only. It does not claim schedules, webhooks, event subscriptions, arbitrary graph execution or external side effects. These remain future milestones.
- Workflow prompts are treated as untrusted task input; they are not executed as shell scripts. Tool grants and approvals remain required for any supported tool action.
- Free-only workflows use the same explicit OpenRouter free-only validation as durable agent tasks. They never silently fall back to paid inference.
