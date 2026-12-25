# React governance workspaces

## Tools & Access
- Uses the workspace tool catalog, grants, approvals and audit APIs.
- Workspace owners/admins manage user-specific grants. Optional expiry, daily invocation limits, project scope and skill scope are submitted to the existing API.
- Members can see their own approval requests; owners/admins can review pending requests and inspect audit events.
- Registry risk and `execution_available` metadata are shown explicitly. A permission or approval is not presented as an executor; this UI never invokes tools.

## Model Evaluations
- Lists prior workspace runs and allows owner/admins to compare up to three enabled provider connections.
- The initial UI submits one test case per run with expected substring checks and optional JSON validity.
- Evaluation generation uses real provider credentials. The user must choose an explicit USD budget cap; providers require configured input/output prices. This evaluator is not covered by the direct-chat/agent free-only guarantee.
- Scores are deterministic check pass ratios only. Output review remains manual; no LLM judge or universal quality claim is made.
- Backend limits remain authoritative: maximum three connections, five cases, $1 budget, output token bound, prompt byte bound and conservative cost preflight.

## Workspace Settings
- Lists current workspace members and roles.
- Owners/admins can create seven-day invitations for member/admin roles, copy invitation URLs when email delivery is unavailable, remove non-owner members and create additional workspaces.
- The current API has no role-edit or workspace-rename endpoint; the UI does not pretend those operations are available.
- Membership, plan limits, role checks and owner protections remain enforced by FastAPI.

## Security boundaries
- Client-side role checks are for presentation only. Every mutation is still authorized by the backend.
- Approval records do not enable unavailable executors. No shell, arbitrary network or filesystem executor is added by this UI migration.
