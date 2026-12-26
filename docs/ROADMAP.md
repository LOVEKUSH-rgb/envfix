# EnvFix roadmap

This roadmap describes intended direction, not a claim that every item is implemented.

## Frontend usability milestone

- [x] Add a responsive authenticated workspace shell with clear navigation across overview, chat, models, skills, agents, projects, tools, evaluations, and workspace settings.
- [x] Add onboarding guidance and page-level usage instructions while preserving existing feature forms and backend integrations.
- [x] Add page-specific primary actions that focus the existing setup/create forms, and make workspace routes deep-linkable with browser back/forward support.
- [x] Apply a consistent responsive panel layout to feature pages while retaining their existing controls and API integrations.
- [x] Complete automated responsive route review and browser-level navigation/critical-flow coverage across all ten routes; final human visual acceptance remains part of the consolidated release test.

## Frontend modernization

- [ ] Complete and verify the full React workspace visual redesign across all ten routes, including shared shell/auth/onboarding, page-specific layouts, consistent forms/tables/status states, responsive behavior, accessibility and a single comprehensive owner review. Shared and page-specific CSS passes are implemented; local rendering, full regression tests and owner review remain.

- [ ] Publish an isolated React preview without changing the legacy production entry point; configure the frontend API origin only through a public HTTPS build-time value, and verify the hosted preview before sharing its URL.

- [x] Establish an isolated React + TypeScript + Vite workspace with a typed ten-route catalog, responsive shell preview, unit tests, and Node 22 CI build.
- [x] Commit `frontend/package-lock.json`; verify clean `npm ci`, typecheck, all frontend tests and production build on Node 22; switch frontend CI to deterministic `npm ci`.
- [x] Implement React authentication and workspace bootstrap for registration, login, verification callback, password recovery, session restore, invitation acceptance, sign-out and authenticated overview; retain legacy API-origin and session-storage rules. (PR #74 merged; CI passed).
- [x] Add regression coverage for pending invitation acceptance and safe query-parameter cleanup; guard async workspace state updates after unmount.
- [x] Add browser-level authentication/session, owner/member workspace transition, and authorization critical-flow tests before production cutover.
- [x] Migrate Tools & Access into React with tool catalog, scoped grants, approval review and audit history; keep server-side authorization authoritative.
- [x] Migrate model Evaluations into React with bounded suites, explicit spend caps, deterministic checks and run history; make paid-call behavior explicit.
- [x] Migrate Workspace Settings into React with member listing, invitation links, member removal and workspace creation using existing server authorization.
- [x] Migrate remaining feature pages into React, including Tools, Evaluations, Settings and Workflows; keep API parity and server authorization.
- [x] Add browser-level navigation and responsive overflow coverage for the complete ten-route React workspace.
- [x] Add initial Playwright Chromium smoke coverage for authenticated navigation across all ten destinations, hash back/forward, and visible login errors (mock API; no provider calls).
- [x] Audit the ten React route implementations and typed API clients against the legacy `envfix-web/index.html`; document nine legacy destinations, the additive Workflows route, connected behavior and remaining parity gates in `frontend/README.md`.
- [x] Expand Playwright coverage for transient overview failures, member permission-denied states, owner/admin-only controls, and accessible backend-error states across eight feature routes; keep provider calls mocked.
- [x] Add mocked browser journeys for Skills, Agents, Tools, Evaluations, Settings, Workflows and Models, including owner/member permission boundaries; CI passed.
- [x] Complete async request lifecycle guards across Chat and all feature workspaces; validate the built React app and non-destructive cutover/rollback rehearsal without changing the current production entry point.
- [x] Migrate the Models hub into React: encrypted provider connections, no-token connection tests, unified catalog, local device pairing/inference controls, observed usage and routing evidence (PR #80 merged; pre/post-merge CI passed).
- [x] Migrate the Projects workspace into React with project creation, bounded file browsing/search, version-pinned staged edits, review diffs, independent approval/rejection, revision history and approval-gated rollback proposals (PR #79 merged; post-merge CI passed).
- [x] Add persistent React AI Chat with private conversation CRUD, unified model selection, direct cloud generation, strict OpenRouter free-only routing, and queued local Ollama inference (PR #76 merged; post-merge CI passed).
- [x] Migrate durable agent task creation and control center into React: provider/skill/project selection, bounded routing and memory options, status history, cancellation/retry, approvals, execution events, and checkpoint inspection (PR #77 merged; post-merge CI passed).
- [x] Migrate the skill library and marketplace into React with inert package review, archive/GitHub import, curated catalog, immutable versions, capability approval, activation/rollback, evaluations, audit history, explicit WASM execution, and visibility-controlled publication/install (PR #78 merged; post-merge CI passed).
- [x] Add browser-level critical-flow coverage across authentication, Chat, Agents, Skills and workspace authorization, including delayed-response and owner/member transition regressions.
- [ ] Switch the local production entry point only after the consolidated Windows/Docker release test and explicit owner approval. (The non-destructive React/legacy serving and rollback rehearsal passed; production remains on envfix-web.)

## AI Chat assistant workspace

- [ ] Evolve the existing persistent Chat into EnvFix's primary assistant and agent workspace. Capability audit and staged architecture are documented in [AI Chat capability audit](AI_CHAT_CAPABILITY_AUDIT.md).
- [x] Milestone A — Reliable conversational core: provider-native role-based message history, bounded server-to-browser streaming, cancellation, retry/error recovery, safe Markdown/code rendering, conversation rename/search, accurate usage and free-only regression coverage. PR #97 merged as `35d872c2b28ec83d1861d88c90fbffca8c6a6972`; post-merge Tests run 51919638265 passed.
- [ ] Milestone B — Secure attachments, document extraction and provider-supported image understanding (active on `feat/chat-file-attachments-multimodal`; acceptance criteria and security boundaries recorded in `PROJECT_STATE.md`).
- [ ] Milestone C — Scoped assistant tools, explicit approval for side effects, and durable AgentTask handoff from Chat.
- [ ] Milestone D — Grounded web research, citations, project-aware coding workflows and context/memory controls.
- [ ] Milestone E — Voice and advanced modalities where supported by provider and browser APIs.
- [ ] For every capability, disclose provider/model support and unknowns; preserve workspace authorization, secret isolation, cost controls and no-paid-fallback guarantees. Deliver one milestone at a time.

## Phase 0 — First usable local release

- [x] One-command Windows setup for the complete web/API/worker/PostgreSQL/Redis stack, generated local secrets, API health wait, safe stop/restart, and documented first-run path (PR #56 merged).
- [x] Add repeatable local stack smoke verification for containers, PostgreSQL, Redis, API schema and frontend (PR #57 merged); worker startup-marker verification is included in the current local-readiness milestone.
- [ ] Verify a real Windows smoke test: register, connect a verified-free model, chat, create a skill-backed task, inspect its timeline, and confirm no paid fallback.

## Phase 1 — Reliable model access

- [x] OpenRouter provider connection and initial free catalog slice (verify current main).
- [x] Unified workspace model catalog across configured cloud connections, live OpenRouter/Gemini/Groq discovery, and paired Ollama inventory (capabilities/pricing retain provenance and unknown values).
- [x] Initial secure local agent pairing, revocation, heartbeat, and Ollama inventory (read-only; no inference relay yet).
- [x] Typed, permission-scoped local inference relay over the outbound agent channel (initial text-only request/response path; verify PR/CI).
- [x] Unified model capability metadata foundation: text observed; vision/tools/structured-output remain unknown unless provider metadata is available.
- [ ] Unified local/cloud model request and usage experience (in progress).
- [x] Persistent AI workspace conversations, history, and model selection across cloud/local models.
- [x] Launch durable cloud agent tasks directly from chat with enabled skills, optional workspace memory, bounded orchestration, task status polling and usage results.
- [x] On-demand provider connection health checks for OpenAI, Anthropic, Gemini, Groq and OpenRouter (model-list request only; no generation tokens; admin-only).
- [x] Free-only routing with strict no-paid-fallback policy for direct chat and durable agent tasks (OpenRouter only; task creation and worker revalidate live eligibility).
- [x] Rolling 1–90 day hosted model usage aggregates with daily/provider breakdowns and explicit priced vs unpriced request counts; recent request details remain separately bounded.
- [ ] Provider-reported rate-limit and quota views with clear provenance.

## Phase 2 — Skills as portable capabilities

- [x] Skill package import and lifecycle foundations (verify current main).
- [x] Workspace skill version history, immutable version uploads, review-before-enable lifecycle, and per-task version pinning.
- [x] Allowlisted per-skill capability request manifests and workspace-admin review; approvals intersect with task-owner workspace grants. No code execution is enabled.
- [x] Initial import-free WebAssembly runtime with fuel/memory/input/output bounds and dual approval gates; Python, shell, native binaries and WASI imports remain unsupported.
- [x] Agent tool-loop integration for selected, approved WebAssembly skills; exact JSON input, selected-version pinning, workspace grant checks, cancellation checks around execution, metadata-only audit, and durable model/tool-result checkpoints for retry recovery. Dedicated worker/process isolation remains planned.
- [x] Skill evaluations and compatibility checks (deterministic text-only checks; no code execution).
- [x] Agent access to bounded, read-only packaged skill reference documents (scripts remain inert).
- [x] Workspace-only and public skill sharing with immutable publication records, scoped discovery, bounded previews, safe copy-install, withdrawal, and provenance audit (marketplace v1).
- [x] Publisher-only private marketplace listings; excluded from public discovery and cross-workspace installs (source workspace library remains shared).
- [ ] Personal-only private skill storage and publisher verification, moderation/abuse reporting, ratings, and licensing policies.
- [ ] Publisher verification, moderation/abuse reporting, ratings, and licensing policies.
- [x] Install, disable, rollback, and audit UX: exactly one active immutable version per workspace skill, explicit rollback by reactivating a reviewed version, lifecycle audit receipts, and regression coverage.

## Phase 3 — Agents and durable workspaces

- [x] Bounded agent tool loop and multi-agent orchestration foundations.
- [x] Workspace memory and retrieval foundations.
- [x] Durable task checkpoints and initial resume behavior.
- [x] Opt-in Planner–Executor–Verifier orchestration with structured bounded plans, one verifier-directed revision, explicit needs-review/unverified states, durable stage checkpoints and shared task spend/free-only controls (PR #94 merged; pre-merge and post-merge CI passed).
- [x] Checkpointed agent model responses and bounded tool results across worker retries; completed skill results are reused after their checkpoint commits. A crash between a pure, host-isolated Wasm computation and its checkpoint may safely recompute it.
- [x] Run each durable agent task in a spawned, killable child process; monitor cancellation/lease ownership, enforce wall-clock timeout, apply POSIX per-child CPU/memory limits and Docker worker-container quotas. Per-task container isolation remains future work.
- [x] Agent project context, bounded file reads, searchable project text, staged file proposals, requester/admin before-after diff review, and task-linked proposal/review outcome events.
- [x] User-facing task lifecycle controls: cancellation, explicit retry, auto-refreshed status, worker heartbeat/lease visibility, execution events and completed checkpoint inspection.
- [x] Human approval checkpoints: exact task/step-bound action payloads, pause/resume without repeating the saved model response, rejection feedback, immutable decision history and task-owner/admin controls.

## Phase 4 — Workflow automation

- [x] Reusable workspace agent-workflow templates with owner/admin controls, manual invocation, idempotent durable run history and task-event inspection (PR #82 merged; CI passed).
- [x] Versioned visual workflow graph definitions and typed-node editor (PR #85 merged; post-merge CI passed).
- [x] Durable graph execution with per-node checkpoints, labelled condition branches, approval gates and shared spend caps (PR #86 merged; post-merge CI passed).
- [x] Bounded recurring schedules with durable idempotent task enqueue (PR #83 merged; post-merge CI passed).
- [x] Authenticated webhook subscriptions, HMAC signatures, replay-window checks, per-subscription event deduplication and durable task triggers (PR #84 merged; post-merge CI passed).
- [ ] Visual graph execution and typed event nodes.
- [x] Durable task dead-letter receipts for exhausted attempts/final lease expiry, with workspace-admin queue inspection and checkpoint-preserving retry (PR #89 merged; post-merge CI passed).
- [ ] Parallel worker pools and new-run replay.
- [x] Approval gates and scoped credentials (task-level approval checkpoints plus project/skill-scoped tool grants).
- [x] Direct workflow-run approval inspection and approve/reject controls (PR #88 merged; backend task authorization remains authoritative).
- [x] Execution history with durable task events and explicit failed-run retry through the existing checkpoint-preserving task lifecycle.
- [ ] Bounded per-workflow metrics for run outcomes, execution duration, attempts, task-event counts and open dead letters (implementation in review on `feat/workflow-observability`).
- [ ] Run replay as a new execution, parallel fan-out and distributed worker scheduling.

## Phase 5 — Platform and ecosystem

- [ ] Stable public API, CLI, and SDK parity.
- [ ] MCP and external app integrations with scoped grants.
- [ ] Team collaboration, shared skills, reusable templates.
- [ ] Usage budgets, cost attribution, plans, and billing safeguards.
- [ ] Admin security, monitoring, backup/restore, production operations.

## Release quality gates

- Tenant isolation and role authorization tested.
- Secrets encrypted and redacted.
- Imported code/instructions treated as untrusted.
- No paid fallback in free-only workflows.
- External calls bounded and failures handled.
- Migrations validated and tests green across supported Python versions.
- User-facing behavior documented and observable.


## Agent workflow automation

- [x] Save reusable workspace-scoped agent workflow configurations and durable manual run history.
- [x] Add bounded recurring schedules (15 minutes to 30 days), owner/admin schedule controls, pause/resume, and next/last-run visibility.
- [x] Claim due schedule occurrences with a conditional database update and idempotent run keys; recover pending submissions and enqueue through the existing durable AgentTask path.
- [x] Add authenticated webhook/event triggers with replay protection and delivery audit (API/UI v1; CI passed).
- [ ] Add visual multi-step workflow graphs, bounded node types, retries, and run replay.


- [x] Chat lifecycle regression: delayed catalog/history responses from a prior workspace cannot overwrite the newly selected workspace; workspace-specific messages and model state are cleared on transition (PR #93; CI passed).
- [x] Governance lifecycle regression: delayed invitation results and clipboard completions cannot update a different workspace section after navigation (PR #93; CI passed).
- [x] Owner/member workspace transition regression: admin-only grant/audit controls and requests are removed for a member workspace and restored for an owner workspace (PR #93; CI passed).
- [x] Responsive browser review: all ten routes checked at 320, 390, 620, 768 and 900 px; no horizontal document/content overflow (PR #93; CI passed).
- [x] Production-build rehearsal: Playwright runs against Vite preview; React assets and the legacy `envfix-web` rollback root are served and checked without modifying the production entry point (PR #93; CI passed).


### React frontend lifecycle coverage

- [x] Skills archive import, inert inspection, explicit capability review, separate enablement, and separately invoked execution requiring an independent server-side tool grant (PR #93; latest CI passed).
- [x] Agents durable task journey: create, inspect timeline/checkpoints, approve a pending action, cancel a task, and retry a failed task; reject stale detail/list responses after selection or workspace changes (PR #93; CI passed).


- [x] Tools & Access browser coverage: owner grant creation/disable with scope, expiry and invocation cap; approval approve/deny; member role must not request admin grant/audit endpoints (PR #93; CI passed).


- [x] Evaluations browser coverage: admin-only bounded run, enabled-provider selection, deterministic output checks, partial failure/cost-unknown display, member restriction, and no real provider calls in CI (PR #93; CI passed).


- [x] Workspace Settings browser coverage: owner invitation and copy link, non-owner removal, workspace creation and one-time key masking/hide, and member-role restrictions (PR #93; CI passed).


- [x] Models lifecycle browser coverage: no-generation provider credential health checks, one-time local-device pairing, and member read-only authorization; stale initial refreshes cannot update unmounted or superseded workspace views (PR #93; CI passed).
- [x] Workflows lifecycle browser coverage: owner creation, versioned graph save, durable run enqueue, recurring schedule, one-time webhook secret, and member restrictions (PR #93; CI passed).


### Chat milestone B — File attachments and multimodal inputs (active)

- [x] Private conversation-scoped attachment persistence and authenticated upload/list/delete endpoints.
- [x] Bounded PDF, DOCX, TXT, Markdown and CSV extraction; strict text decoding; bounded archive and page/row processing.
- [x] Explicit document context selection and labelled untrusted-content injection into cloud chat; include extracted context in preflight estimate.
- [x] Initial upload ownership/signature regression tests.
- [x] Exact provider/model vision allowlist and provider-native OpenAI-compatible, Anthropic and Gemini image payload construction; unknown models and local Ollama remain blocked.
- [x] Browser attachment lifecycle journeys: upload, preview, explicit document selection, image selection passed to the provider request, and removal; stale upload completion is scoped to its original workspace/conversation.
- [x] Backend ownership/signature/content rejection, CSV/DOCX extraction and external-relationship rejection, aggregate image-payload limit, model capability and provider payload tests; SQLite/PostgreSQL migration checks and Python 3.10/3.11/3.12 CI; frontend build/unit tests, browser tests and Docker backend image build pass on the latest implementation head.
- [ ] Run live-provider smoke tests using the user's own configured connections.
- [ ] Local Windows/Docker release test remains deferred until the consolidated release gate.


## Independent AI Operating System — long-term product roadmap

This is the chosen long-term direction, not a claim that all capabilities are implemented. Preserve existing work and deliver one substantial milestone at a time.

### Product foundations and existing commitments

- [ ] Finish the active Chat milestone B attachment work: complete remaining local/live-provider checks as appropriate, owner review, and explicit merge approval. Keep deployment deferred.
- [ ] Complete the existing frontend review/release gates and preserve the current legacy production entry point until consolidated acceptance and explicit approval.
- [ ] Conduct a repository-wide architecture/capability audit against the Independent AI Operating System vision before starting new large feature work.
- [ ] Maintain AGENTS.md, PROJECT_STATE.md, docs/DECISIONS.md, and this roadmap as the durable source of project continuity.

### System roadmap

1. **Skills ecosystem (first-class product capability):** continue the internal repository-style skills system inspired by https://github.com/IdentityCop/car-negotiation-skill. Expand domain coverage and curated/community catalog; preserve package metadata, instructions, examples, reference files, Git/archive import, provenance, immutable versions, review-before-enable, capability manifests, scoped grants, evaluation, invocation, rollback, publication and safe installation. Never reduce this to external links or auto-execute imported code.
2. **Continuity Engine:** durable episodic, semantic, procedural, project and decision memory; isolated personal/work/project/team scopes; provenance and versioning; hybrid exact/keyword/semantic retrieval; conflict/supersession handling; automatic project checkpoints; context reconstruction; task receipts; cross-model session handoff; user inspect/correct/export/delete controls; retrieval-quality tests and backups.
3. **Intelligence Engine:** provider-neutral model gateway and capability registry; task-based routing with user override; model discovery; quality/cost/latency evaluation; token/context optimization; provider failure detection and safe alternatives; transparent explanations. Preserve strict no-paid-fallback behavior for free-only tasks.
4. **Managed Compute Engine:** provider-neutral adapters for multiple production GPU/inference providers; model deployment and lifecycle; optional local runtime/device agent; hardware detection; scale-to-zero/idle shutdown where available; quotas, spend caps, attribution, cold-start/availability disclosure, and transparent subscription/pay-as-you-go economics. Do not rely on free notebook sessions as production infrastructure.
5. **Agent Operating System:** durable Planner–Executor–Verifier; acceptance criteria and task plans; safe tool/skill execution; multi-agent coordination; checkpoints, cancellation, retry and recovery; approval gates; task receipts; handoff between agents/models; audit and rollback.
6. **Knowledge and Research Engine:** bounded secure document handling; project-aware knowledge; authorized external connectors; hybrid search; source-grounded research and citations; verification of source existence/relevance; explicit evidence vs inference.
7. **Trust and Governance Engine:** personal/work/project/team memory boundaries; role and resource scopes; permission tiers; secret isolation; sandboxing; explicit approval for destructive/external side effects; immutable audit receipts; backup/restore; data retention and deletion controls.
8. **Portability and Ecosystem:** documented provider-neutral memory/project/skill/workflow formats; import/export; stable API, CLI and SDK; MCP and external app connectors; team collaboration; reusable templates; skill publisher verification, moderation and licensing.
9. **Quality and Economics:** AI quality laboratory; cost per successful task; provider/GPU cost visibility; forecasts and hard budgets; reliability metrics; opt-in privacy-preserving failure feedback; service health and graceful degradation.

### User problems this vision targets

Model choice confusion; unreliable agents; lost context; unpredictable cost and token waste; local model setup/hardware barriers; fragmented knowledge; hallucinations and weak citations; unsafe agent actions; multi-agent coordination; and provider lock-in.

### Delivery rule

Do not implement every idea at once. Complete the active milestone, audit existing foundations, identify the highest-value missing capability, then implement/test/fix/verify it as one cohesive milestone with few meaningful commits. Never merge without explicit owner approval. Keep production deployment deferred until the complete product and consolidated release testing are ready.
