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

Use `npm ci` for clean, reproducible installs from the committed `package-lock.json`. When intentionally changing dependencies, update `package.json` and `package-lock.json` together with `npm install`, then verify from a clean checkout with `npm ci`. CI uses Node.js 22 and `npm ci --ignore-scripts --no-audit --no-fund`. The Chromium smoke suite runs with `npm run test:e2e`; Playwright builds the React app and serves `frontend/dist` through Vite preview before running the mocked journeys. It never calls paid model providers.

The build output is written to `frontend/dist/`.

## Authentication and workspace bootstrap

The React entry point now implements the account and session boundary against the existing FastAPI API:

- API origin resolution matches the legacy deployment rule: an explicit `envfix-api-base` origin wins; loopback development defaults to `http://127.0.0.1:8000`; other deployments use the page origin. Remote API origins must use HTTPS and may not contain credentials, paths, queries, or fragments.
- Access tokens remain in tab-scoped `sessionStorage` under the existing `envfix_token` key. They are sent only in the Authorization header, never in URLs or persistent local storage.
- Registration, sign-in, email verification callback, forgot/reset password, session restoration, invitation acceptance, sign-out and workspace overview use the existing API contracts.
- A rejected authenticated request clears the local session. Sign-out clears the local token even if the server cannot be reached; the UI does not claim server revocation succeeded when it could not be confirmed.
- Workspace membership and overview data are fetched from the API. Server-side authorization remains authoritative.

## Migration boundary

The existing `envfix-web/index.html` remains the production entry point. The React app now implements all ten workspace routes and has automated feature-critical, authorization, responsive and production-build coverage, but it has not been switched into production. The non-destructive cutover/rollback rehearsal is green; actual local entry-point switching remains deferred until the consolidated Windows/Docker release test and explicit owner approval. No iframe or unsafe HTML injection is used to bridge the old UI.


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
- These React routes remain isolated from the production static entry point. Browser authorization coverage and the non-destructive rollback rehearsal are green; actual cutover awaits the consolidated local release test and owner approval.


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
| AI Chat | Persistent conversations, cloud/local model selection, usage display, free-only routing | Browser tests cover free-only no-paid-fallback behavior and delayed old-workspace catalog/history responses; workspace data is cleared on switch |
| Models | Provider CRUD/health checks, unified catalog, local-device pairing/capability, usage and routing evidence | Mocked browser journeys cover no-generation credential health checks, one-time local pairing, and member read-only restrictions; no provider generation or real device pairing occurs in CI |
| Skills | Archive/GitHub import, immutable versions, capability review, enable/disable, WASM action, marketplace and audit | Mocked browser journey covers inert import, capability review, separate enablement and explicit execution requiring an independent workspace tool grant |
| Agents | Durable task creation, history, polling, approvals, cancel/retry and checkpoints | Mocked browser journey covers task creation, failed-task retry, event/checkpoint inspection, explicit approval and cancellation; task polling/detail requests ignore stale responses. No provider/model execution occurs in CI |
| Projects | Project CRUD, bounded file browse/search, staged proposals, diff review, approval/rejection and rollback proposals | Browser test covers stage → inspect diff → approve → verify applied |
| Tools & Access | Tool catalog, scoped grants, approvals and audit | Mocked browser journeys cover admin grant creation with project/skill scope, expiry and daily cap, disabling grants, approve/deny decisions, and member-role hiding; member views do not request admin grant/audit endpoints |
| Evaluations | Bounded model comparison, spend cap, deterministic checks and history | Mocked browser journey covers enabled-provider selection, prompt/expected checks, JSON validation, budget/token limits and partial failure with unknown final cost; member cannot submit runs; no real provider calls occur in CI |
| Workspace Settings | Member listing, invitations, member removal and workspace creation | Mocked browser journey covers owner invitation creation and clipboard copy, non-owner member removal, new workspace creation, one-time key masking/hide, and member-role restrictions; no admin mutations are requested by members |
| Workflows | Workflow templates, graph editing, run history, schedules, webhooks, approvals, dead letters and metrics | Mocked owner/member browser journeys cover workflow creation, graph save, durable enqueue, schedules, webhook secret handling and member restrictions; responsive metrics controls wrap at 320 px; additive capability with no corresponding workflow destination in the legacy shell |

The legacy production shell currently defines nine workspace destinations; Workflows is an additional React capability. The React app is built separately and is not wired as the production entry point. No production cutover has been performed. The non-destructive cutover/rollback rehearsal now serves both roots, verifies React assets, confirms the legacy entry point is unchanged, and checks that the Windows launcher still selects `envfix-web`. Keep `envfix-web/index.html` active until the consolidated local release test and owner-approved cutover.

The shared stylesheet has responsive breakpoints and visible keyboard focus outlines. Automated browser checks cover all ten routes at 320, 390, 620, 768 and 900 px with no horizontal overflow; route-specific backend-error states are covered across eight feature routes. Async lifecycle guards now cover Chat and every feature workspace, including workflow graph saves and Governance section changes. Final human visual acceptance remains part of the consolidated release test.


## Agents lifecycle browser coverage

The Agents browser journey uses a fully mocked workspace API. It covers retrying an exhausted task, creating a durable task with an explicitly selected provider, inspecting task events and saved checkpoints, approving one exact pending action, and requesting cancellation. The test queues and controls tasks only; it does not run a worker or make a provider/model request. The React page also invalidates stale task-list and detail responses so a slower request for an earlier selection cannot overwrite the current task view.


## Tools & Access browser coverage

The Tools & Access browser journeys use a fully mocked workspace API. An owner can create a member-specific tool grant with independent project and skill scopes, expiry, and daily invocation cap, disable it, and approve or deny exact pending requests. A regular member sees the catalog and approval state but neither admin controls nor admin-only grants/audit requests. No tool executor or external side effect runs in browser CI.


## Evaluations browser coverage

The Evaluations browser journey uses a fully mocked workspace API. It verifies that only enabled connections are offered, the user explicitly selects providers and a bounded prompt, JSON/text checks and spend/token caps are submitted, and partial provider failure plus unknown final cost remain visible in run history. The test watches for direct provider-host requests and asserts none occur. A regular member can inspect history but cannot submit a run. Real evaluation runs may incur provider charges; CI never contacts providers or performs generation.


## Workspace Settings browser coverage

The Workspace Settings browser journeys use a mocked auth/workspace API. An owner can create a member invitation, copy its invitation link, remove a non-owner member, and create another workspace. The one-time team key is rendered only in a password-masked field and can be explicitly hidden. A regular member can view the membership list but receives no invitation, removal, or workspace-creation controls and makes no admin mutation requests. CI uses fixture-only invitation links and team keys; it sends no email and creates no real workspace.


## Workflows browser coverage

The Workflows Playwright journeys use a fully mocked workspace API. The owner flow creates a reusable free-only workflow, adds and saves an approval node in its versioned graph, queues a durable run, configures a bounded recurring schedule, and creates a webhook subscription while verifying its one-time secret is shown only in the creation response. The member flow can inspect a saved workflow but cannot run it, edit its graph, create schedules, or manage webhook triggers. CI makes no provider-host requests, model generations, webhook deliveries, or paid calls.


## Models lifecycle browser coverage

The Models Playwright journeys use mocked workspace APIs. An owner can run a provider credential health check against the dedicated model-list test endpoint and inspect its normalized result; the test asserts that no model-generation request occurs. Owners can also create a single-use local-agent pairing code. Member views remain read-only: provider creation/testing/enablement/deletion and device pairing/inference/revocation controls are not rendered, and the browser test asserts no administrative mutation request is issued. These fixtures do not contact model providers or pair a real computer.

The Models workspace receives the active workspace role from the authenticated shell. Read-only catalog, usage and device inventory remain available to members, while provider and local-device administration is exposed only to workspace owners/admins. Async initial refreshes are invalidated on unmount and superseded requests cannot overwrite newer workspace data.


## Production-build and rollback rehearsal

The production build is emitted to `frontend/dist/`. Browser CI runs its full Playwright suite against that built output using Vite preview, not the development server. The `scripts/verify_frontend_cutover.py` check independently serves both the React build and the existing `envfix-web/` entry point, verifies their referenced assets, and confirms that the Windows local launcher still selects `envfix-web`.

This is a non-destructive cutover rehearsal, not a production switch. The legacy entry point and local launcher remain unchanged. If a future deployment selects the React build, rollback remains selecting the existing `envfix-web/` directory; no legacy files are overwritten by the rehearsal. A real Windows/Docker release smoke test and explicit owner approval are still required before any production entry-point change.


## Chat and Governance lifecycle coverage

- Chat invalidates requests when the workspace changes, clears workspace-scoped conversation/model state immediately, and ignores late catalog, history, message and generation results from the prior workspace. A delayed-response Playwright regression verifies that an earlier workspace cannot overwrite the newly selected one.
- Governance invalidates action results when navigating between Settings and Tools sections. Invitation and workspace-creation results are applied only after the originating view is still current; clipboard completions are similarly guarded. A delayed-invitation Playwright regression verifies that a response from Settings cannot populate the view after navigating away and back.
- The shared Governance component is reused across Workspace Settings, Tools & Access and Evaluations. The section-generation guard prevents an old action from updating state after the component changes section without unmounting.

## Workspace role transitions and responsive coverage

- Browser tests switch between owner and member workspaces and verify that owner-only grant/audit controls and requests are recalculated for the selected workspace role.
- The full ten-route workspace is exercised at 320, 390, 620, 768 and 900 px. Tests assert both document and main-content widths remain within the viewport. The Workflows metrics panel stacks its heading and wraps controls on narrow screens.


## Isolated hosted preview

The React app can be deployed independently from the legacy production frontend.

1. Create a separate Vercel project for this repository and set its **Root Directory** to `frontend`.
2. Use the detected Vite settings: install `npm ci`, build `npm run build`, output `dist`.
3. If a backend has been deployed, set `VITE_ENVFIX_API_BASE` in the Vercel project to its HTTPS origin (origin only; no path, query, credentials or trailing API route). Vite injects this value into the API-base meta tag at build time.
4. Allow the exact Vercel preview/production origin in the backend CORS configuration before attempting sign-in.

Without an API origin and reachable backend, the deployment is a **visual frontend preview only**: the sign-in UI loads, but registration, login and workspace API operations cannot succeed. Never put provider keys, database credentials, signing secrets or user tokens in Vite/Vercel public build variables.

The Vercel configuration in this directory adds baseline browser security headers. It does not alter the legacy `envfix-web/` production site or trigger a production cutover.
