# EnvFix React frontend

This directory is the incremental React + TypeScript + Vite migration target.

## Development

Requires Node.js 22 or newer.

```bash
npm ci
npm run dev
npm test
npm run test:e2e
npm run typecheck
npm run build
```

Use `npm ci` for clean, reproducible installs from the committed `package-lock.json`. When intentionally changing dependencies, update `package.json` and `package-lock.json` together with `npm install`, then verify from a clean checkout with `npm ci`. CI uses Node.js 22 and `npm ci --ignore-scripts --no-audit --no-fund`. The Chromium smoke suite runs with `npm run test:e2e`; it mocks the API and never calls paid model providers.

The build output is written to `frontend/dist/`.

## Authentication and workspace bootstrap

The React entry point now implements the account and session boundary against the existing FastAPI API:

- API origin resolution matches the legacy deployment rule: an explicit `envfix-api-base` origin wins; loopback development defaults to `http://127.0.0.1:8000`; other deployments use the page origin. Remote API origins must use HTTPS and may not contain credentials, paths, queries, or fragments.
- Access tokens remain in tab-scoped `sessionStorage` under the existing `envfix_token` key. They are sent only in the Authorization header, never in URLs or persistent local storage.
- Registration, sign-in, email verification callback, forgot/reset password, session restoration, invitation acceptance, sign-out and workspace overview use the existing API contracts.
- A rejected authenticated request clears the local session. Sign-out clears the local token even if the server cannot be reached; the UI does not claim server revocation succeeded when it could not be confirmed.
- Workspace membership and overview data are fetched from the API. Server-side authorization remains authoritative.

## Migration boundary

The existing `envfix-web/index.html` remains the production entry point. The React frontend is not yet a replacement for all feature pages; do not switch production until feature parity, browser-level critical-flow tests, and rollback checks are complete. No iframe or unsafe HTML injection is used to bridge the old UI.


## Persistent AI Chat

- The unified model catalog supplies connected cloud models and paired local Ollama models. Only online, inference-enabled local devices are offered.
- Conversations are private to the signed-in creator inside the selected workspace. Message history is persisted through the workspace chat API.
- Cloud requests use the existing model gateway and its server-side provider credential, role, free-only, and cost-preflight checks. Provider keys are never read by the React client.
- Free-only mode selects the OpenRouter provider-managed free router only. The backend enforces the no-paid-fallback policy; availability and rate limits are not guaranteed.
- Local Ollama requests are queued through the paired outbound agent and polled through the authenticated workspace API. Hosted cost is not presented as a measured local hardware cost.
- Conversation content is rendered as text. The UI does not interpret model output as HTML or execute returned code.
- Cloud generation remains restricted by backend owner/admin authorization; local inference requires an online device with inference enabled by a workspace admin.



## Durable Agents workspace

- The React Agents route creates durable workspace tasks through the existing task API, with provider, enabled skill, optional project context, free-only policy, budget estimate, routing strategy, step limit, workspace memory, and bounded multi-agent orchestration controls.
- Task history refreshes while the page is visible. Task details include worker lease/heartbeat metadata, result/error, append-only execution events, human approval requests, and completed checkpoints.
- Cancellation, explicit retry, and approval/rejection decisions use existing backend endpoints. Server-side membership, role, task ownership, free-only eligibility, and tool-grant checks remain authoritative.
- A queued task is not represented as completed: a worker must claim and execute it. The React Agents route remains isolated from the production static entry point until migration and browser-level quality gates are complete.


## Skills library and marketplace

- React Skills uses existing APIs for archive/GitHub import, starter installs, review, immutable versions, capability approval, enable/disable, evaluation, audit, explicit WebAssembly execution, marketplace preview/install, and visibility-controlled publication.
- Package files and marketplace previews are inert text. New installs remain disabled pending review; activation requires untrusted-content acknowledgement.
- Backend role checks, one-active-version constraints, independent workspace tool grants, publication rights attestation, and marketplace provenance remain authoritative.
- The legacy static frontend remains production until remaining migrations, browser-level critical-flow/security tests, and rollback checks are complete.

## Projects workspace

- Projects are workspace-scoped and use the existing database-backed project API.
- Browse and read bounded text files, search indexed project text, inspect file revisions, and stage a complete-file proposal pinned to the version read.
- Change proposals remain pending until an independent workspace owner/admin approves or rejects them. The backend prevents requesters from approving their own proposal and rechecks expected versions before applying.
- Rollback creates another staged proposal from an immutable prior revision; it never rewrites history or bypasses review.
- Project file content and diffs render as plain text and are never executed by the frontend.

## Models hub

The React Models page reuses the existing workspace APIs for encrypted provider connections, non-generative connection tests, unified live/cloud/local catalog, one-time local-agent pairing and revocation, local inference capability controls, observed usage aggregates and empirical routing evidence. It never displays or stores a saved provider API key after the create request. Unknown provider pricing, quotas and capabilities remain explicitly unknown; observed usage is not provider-reported remaining quota.


## Tools, evaluations and workspace settings

- React Tools & Access reuses the workspace tool registry, per-user grants, approval queue and audit endpoints. Grants are owner/admin managed, can be time/rate bounded, and remain subject to backend checks. An approval record does not make a tool executable; catalog entries explicitly distinguish implemented executors from unavailable ones.
- Model Evaluations compare up to three enabled provider connections with a small user-supplied deterministic test suite. Runs require an owner/admin, configured input/output prices and an explicit spend cap. This path can make paid provider calls and has no free-only guarantee; results are not semantic quality rankings and require manual review.
- Workspace Settings lists members, creates member/admin invitations, removes non-owner members and creates additional workspaces. The backend enforces membership, roles, plan limits and owner protections.
- These React routes remain isolated from the production static entry point pending browser-level security coverage and rollback validation.


## Reusable agent workflows

- Owners/admins can save a reusable agent-task configuration with a selected enabled provider, optional enabled skill, model override, free-only policy, optional spend cap, step limit, bounded orchestration and explicit workspace-memory toggle.
- Manual workflow runs enqueue ordinary durable AgentTask records. Existing task worker leases, child-process timeout, checkpoints, approvals, cancellation and free-only model revalidation remain authoritative.
- Each run has an idempotency key and links to the underlying task's status, result, error and append-only events.
- Members can inspect workspace-shared workflows and run history; only owners/admins can create, disable or invoke them.
- Workflow definitions can include a bounded visual DAG. Runs snapshot the graph revision and checkpoint completed nodes so retries resume safely.
- Owners/admins can configure recurring schedules (15 minutes to 30 days) and authenticated webhook subscriptions. Webhook secrets are shown once; delivery signatures, replay windows, event allowlists and deduplication are enforced server-side.
- The Workflows route exposes run history, operational metrics, schedule/webhook controls, approval gates and the admin dead-letter queue with checkpoint-preserving retry. Server-side workspace permissions remain authoritative.


## React migration parity audit — 2026-12-25

The source audit compared the ten React destinations, their typed API clients, and the existing production document at `envfix-web/index.html`.

| React destination | Connected behavior present in source | Verification boundary |
| --- | --- | --- |
| Overview | Authenticated account/workspace summary and route directory | Browser navigation and session restoration |
| AI Chat | Persistent conversations, cloud/local model selection, usage display, free-only routing | Browser test covers a mocked free-only request failure and asserts there is no paid retry |
| Models | Provider CRUD/health checks, unified catalog, local-device pairing/capability, usage and routing evidence | Provider creation, encrypted-key handling at the UI boundary, and route-level backend-error rendering are browser-tested; provider health/device pairing still need browser coverage |
| Skills | Archive/GitHub import, immutable versions, capability review, enable/disable, WASM action, marketplace and audit | Permission-denied and route-level backend-error UI covered; full import/review/activation journey still needs browser coverage |
| Agents | Durable task creation, history, polling, approvals, cancel/retry and checkpoints | Route-level backend-error UI covered; full durable-task journey still needs browser coverage |
| Projects | Project CRUD, bounded file browse/search, staged proposals, diff review, approval/rejection and rollback proposals | Browser test covers stage → inspect diff → approve → verify applied |
| Tools & Access | Tool catalog, scoped grants, approvals and audit | Member role hides admin grant controls; server remains authoritative |
| Evaluations | Bounded model comparison, spend cap, deterministic checks and history | Evaluation can make paid provider calls; no paid generation is used in CI |
| Workspace Settings | Member listing, invitations, member removal and workspace creation | Member role gating is covered; invitation/create journeys still need browser coverage |
| Workflows | Workflow templates, graph editing, run history, schedules, webhooks, approvals, dead letters and metrics | Route-level backend-error UI covered; additive capability with no corresponding workflow destination in the legacy shell |

The legacy production shell currently defines nine workspace destinations; Workflows is an additional React capability. The React app is built separately and is not wired as the production entry point. No production cutover or rollback exercise has been performed. Keep `envfix-web/index.html` active until the remaining browser journeys, responsive review, authorization evidence, deployment cutover and rollback checks pass.

The shared stylesheet has responsive breakpoints and visible keyboard focus outlines. Remaining UX work includes deeper small-screen browser review, route-specific loading/empty/error-state checks, and async request lifecycle guards in some non-chat pages. A visible React route or a successful build is not proof of feature parity.
