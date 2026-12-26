# CURRENT HANDOFF — EnvFix AI Chat assistant workspace

Last verified: 2026-12-26 (UTC).

## Active milestone — Chat milestone B: secure attachments and multimodal inputs

- Repository: https://github.com/LOVEKUSH-rgb/envfix
- Base: main at 35d872c2b28ec83d1861d88c90fbffca8c6a6972; milestone A (reliable conversational core) is merged and post-merge CI passed.
- Feature branch: `feat/chat-file-attachments-multimodal`.
- PR #98: https://github.com/LOVEKUSH-rgb/envfix/pull/98. Ready for owner review; do not merge without explicit owner approval.
- Product objective: make EnvFix Chat the primary assistant and agent workspace, with premium-assistant-class capabilities where supported, while preserving multi-provider/local model access, free-only safety, usage visibility, skills, projects, scoped tools, durable agents and approvals.
- Capability audit and architecture guardrails: `docs/AI_CHAT_CAPABILITY_AUDIT.md`; milestone design: `docs/CHAT_ATTACHMENTS_DESIGN.md`.
- Implemented in milestone B: private conversation-scoped database attachment storage; authenticated upload/list/delete; bounded PDF, DOCX, TXT, Markdown and CSV extraction; JPEG/PNG/WebP verification and private storage; explicit selection of up to five attachments per message; untrusted source labelling; preflight cost accounting; exact provider/model vision allowlist; native OpenAI-compatible, Anthropic and Gemini image payloads; local Ollama and unknown models blocked.
- Current automated coverage includes upload ownership/signature rejection, CSV/DOCX extraction and external-relationship rejection, aggregate image payload bounds, provider vision capability/native payload tests, browser document and image-selection journeys, existing chat suites and migration checks.
- Latest pre-consolidation head `10d5744b87d297155ba3d234bb16afeb7d394e56` passed frontend typecheck/build/unit tests, browser attachment/document/image lifecycle and workspace smoke tests, SQLite/PostgreSQL migration checks, backend Docker image build, and Python 3.10/3.11/3.12 suites in run `51925618711`. EnvFix action check `51925618755` passed. The branch is being consolidated to one milestone commit; CI will rerun on the consolidated head.
- Code review findings addressed: selected vision images now reach the provider request, per-message image bytes are capped at 10 MiB, upload results cannot leak into another active conversation, and partial uploads remain visible. Remaining release checks: live-provider smoke tests using configured connections and consolidated local Windows/Docker end-to-end testing.
- Keep deployment and production cutover deferred. The backend is not deployed. Do not treat a frontend preview as full-stack production.
- Distinguish implementation, automated tests, CI-passed, merged, deployed and manually end-to-end-tested.

------

## Latest progress — page-specific frontend refinement

- Added a second cohesive visual pass in `frontend/src/design-system.css` for the actual component families used across Models, Skills, Agents, Projects, Tools & Access, Evaluations, Workspace Settings and Workflows. This fills gaps left by the shared foundation: model usage/catalog and pricing summaries, built-in skill cards and event history, agent orchestration/verifier reports and task history, project search/file/revision/review surfaces, governance risk/check states, workflow run/schedule/webhook cards and graph editor controls.
- Added consistent panel-heading/count treatments, status pills, inline checkbox rows, responsive two-column grids and mobile stacking. Existing application logic and API clients were not changed.
- CSS structural sanity check: opening and closing brace counts match (308/308). This is not a substitute for Vite build, browser rendering, accessibility review or Playwright.
- Owner has explicitly asked for one complete frontend pass before checking the result. Do not request interim screenshots or stop for page-by-page approvals.
- Still outstanding: inspect all routes as a cohesive whole, identify and fix any remaining visual/interaction issues, run build/typecheck/unit/Playwright, check actual Docker API journeys and mobile/desktop rendering, then provide one comprehensive review. Previous green baseline (build, 74 unit tests, 27 Playwright tests) predates this design-system work and must be rerun.
- No PR, merge, deployment, or production cutover yet. Keep the legacy production frontend untouched.

# CURRENT HANDOFF — READ THIS FIRST

Last updated: 2026-12-26 (UTC).

## Active milestone — complete React frontend redesign

- Owner explicitly approved completing the entire frontend before any further page-by-page visual review. Do not interrupt implementation with incremental screenshot requests; request one comprehensive review only after all ten routes and shared experiences have received the complete design pass.
- Active feature branch: `feat/envfix-frontend-redesign`; base branch remains `main`. Latest known remote head before this design-system pass: `3189d55a932a282ddce9e4943ba27597be365ad7`.
- Preserve all ten routes, existing backend API contracts, workspace/role authorization, authentication/session behavior, provider-secret handling, and the legacy `envfix-web` production entry point.
- Design direction remains warm, natural, restrained and editorial: clear page hierarchy, page-specific task layouts, readable surfaces, consistent controls, helpful empty/loading/error/success states, responsive behavior, keyboard accessibility and reduced-motion support.
- Implemented in this pass: introduced `frontend/src/design-system.css` as a cohesive shared visual layer covering the workspace shell, overview/onboarding, authentication, Chat, Models, Skills, Agents, Projects, Tools & Access, Evaluations, Workspace Settings, Workflows, graph editor, forms, tables, notices, status states and mobile breakpoints. Imported it after the existing styles in `frontend/src/main.tsx`; the legacy stylesheet and feature behavior remain intact.
- The design-system addition is not yet locally typechecked/built/tested, browser-tested, visually reviewed, or CI-verified. Previous local baseline before this addition was: production build passed, 74/74 unit tests passed, and 27/27 Playwright tests passed. Those results do not validate the new stylesheet.
- Remaining work in this milestone: inspect the complete component markup against the new design layer; close any missing selectors/layout issues; improve shared shell/onboarding and page-specific information hierarchy where needed; review all ten routes as one cohesive product; add regression coverage where meaningful; run typecheck, unit tests, production build and Playwright; fix failures; update this handoff and design decisions; then open one substantial draft PR.
- Do not ask the owner to inspect individual pages during implementation. Once all work is complete and automated checks pass, ask for one comprehensive review of the whole frontend.
- Keep local Windows/Docker and production release testing separate from this visual milestone. Do not deploy, merge, or switch production entry points without the owner's explicit approval.

---

# CURRENT HANDOFF — READ THIS FIRST

Last verified: 2026-12-26 (UTC).

## Active milestone — EnvFix frontend design and usability overhaul

- Feature branch: `feat/envfix-frontend-redesign`, based on main at `d1c4240fbb61804e909ba7359c79f511d1dd7dc0`.
- Owner approved a full visual and UX redesign after reviewing the current React frontend and reporting that it feels generic, AI-generated, visually mediocre, and difficult to understand.
- Preserve all existing React routes, backend API contracts, workspace authorization, provider-secret handling, and current feature behavior. Do not change the legacy `envfix-web` production entry point.
- Design direction: warm, natural, restrained, editorial developer-product aesthetic; clearer typography and information hierarchy; purposeful page-specific layouts; plain-language explanations; guided first actions; accessible controls; responsive behavior; subtle motion; selective interactive 3D only where it improves understanding.
- Initial implementation on this branch: new light, warm-neutral design tokens and visual layer in `frontend/src/styles.css`; redesigned authenticated overview with three clear starting actions (connect a model, start a conversation, delegate a task); more legible workspace summary labels; icon-led navigation.
- Current work is partial and NOT yet automated-tested, CI-passed, merged, deployed, or visually accepted by the owner. Do not claim the redesign milestone is complete.
- Three.js / React Three Fiber and any additional animation/chart dependencies are not yet added. Add them only with a clear user-facing purpose, compatible lockfile updates, performance fallback, reduced-motion/accessibility handling, and tests. The initial CSS orbital mark is decorative, not a claim of Three.js integration.
- Remaining milestone work: review and redesign all ten route experiences individually; improve first-run/auth onboarding and contextual explanations; audit feature-specific layouts, forms, empty/loading/error states, navigation and responsive behavior; add meaningful motion and a purposeful 3D experience; add/adjust visual and browser tests; run typecheck, unit tests, production build and Playwright; fix all failures; update design documentation and this handoff; open one substantial draft PR only after implementation and verification.
- Keep local Windows/Docker review in the owner's current workflow: use the isolated feature branch and port 5174 for React review, keep the existing backend and data intact, and never switch production to React until full product/release acceptance and explicit owner approval.
- Continue one milestone at a time, with a small number of substantial commits. Never write to main or merge without explicit owner approval.

---

# CURRENT HANDOFF — READ THIS FIRST

Last verified: 2026-12-26 (UTC).

## Owner workflow
- Work one substantial milestone at a time on a feature branch; never write directly to main.
- Prefer one cohesive PR and one meaningful commit. Implement, test, fix, verify, then update the handoff and open a draft PR.
- Never merge without explicit owner approval. After merge, verify the merge SHA and post-merge CI.
- Defer local Windows/Docker testing until the consolidated product/release test. Do not ask for local tests after each feature.
- Distinguish implemented, automated-tested, CI-passed, merged, deployed and manually end-to-end-tested.

## Verified repository baseline
- Repository: https://github.com/LOVEKUSH-rgb/envfix
- Main merge commit: a4500ab67ae662671e067cd77976249ffaafac61 (PR #94).
- PR #94, "Add bounded Planner–Executor–Verifier task orchestration", is merged.
- Post-merge Tests workflow run 51839117356: passed.
- The React frontend has ten workspace routes and 27 passing mocked browser tests; its production build and non-destructive legacy cutover/rollback rehearsal pass in CI.
- The production entry point remains envfix-web/index.html. No production cutover or local Windows/Docker release test has occurred.
- The first usable end-to-end release is not declared ready.

## Active milestone — Safe React preview deployment
- Feature branch: feat/react-preview-deployment.
- Prepare the React app for an isolated Vercel preview using frontend/ as the project root; do not modify or replace the legacy envfix-web production entry point.
- The preview must not contain provider credentials or other secrets. The API origin is a public HTTPS configuration value, supplied as VITE_ENVFIX_API_BASE at build time.
- A Vercel connection is required before an actual hosted preview can be deployed. No preview URL has been created or verified yet.
- Frontend-only hosting can display the React sign-in experience, but authenticated workspace functionality requires a deployed HTTPS backend and matching CORS configuration.
- Keep the PR draft until configuration, build and CI checks are complete. Never merge without explicit owner approval.

## Product/release boundary
- Planner–Executor–Verifier is implemented, tested, merged and post-merge CI-passed.
- Defer production entry-point switching until the consolidated Windows/Docker journey succeeds and the owner explicitly approves cutover.
- Release journey: connect a verified-free model, complete a skill-backed project task, inspect its timeline and approved project change, and prove unavailable/invalid free-model conditions never fall back to paid usage.


---



Last verified: 2026-12-25 (UTC). This section is the authoritative active-work handoff. Preserve the historical milestone record below; append new verified outcomes rather than replacing prior history.

## Owner's workflow rules (must follow)

- Work on exactly **one milestone at a time**: select it, complete it end-to-end, run the relevant automated tests, fix failures, verify acceptance criteria, update this file, and only then select another milestone.
- Prefer one substantial, coherent milestone PR and one meaningful commit over many tiny commits. Include implementation, tests, docs, and required UI/API changes together when practical.
- Work on a feature branch, never directly on `main`. Never merge a PR without the owner's explicit approval.
- After approval and merge, verify the merge SHA and post-merge GitHub Actions. Retrieve CI logs directly; do not ask the owner to paste logs.
- Distinguish implemented, automated-tested, CI-passed, merged, deployed, and manually end-to-end-tested. Never claim one state implies another.
- Local Windows/Docker end-to-end testing is intentionally deferred until the consolidated product/release test pass. Do not repeatedly ask the owner to start Docker or test each incremental milestone.
- Preserve completed work and existing behavior. Read `AGENTS.md`, this file, `docs/DECISIONS.md`, the relevant feature guide, and `docs/ROADMAP.md` at the start of a major session. Inspect actual GitHub state before continuing.
- The owner wants initiative and concise updates. If context is lost, this handoff and live repository state take precedence over chat history.

## Active milestone — React frontend completion and owner review

The React frontend implementation and its automated critical-flow coverage are complete on the active frontend branch, pending final consolidated-commit CI and owner review. Do not begin Planner–Executor–Verifier or another roadmap milestone until this PR is reviewed and the owner explicitly approves the merge.

### Current verified repository baseline

- Repository: https://github.com/LOVEKUSH-rgb/envfix
- Default branch: `main`; current main SHA: `9aff3e486c49cfe4b51f0f0751d2cad1e0f6a2d5`.
- Active branch: `feat/frontend-skills-lifecycle`.
- PR #93: https://github.com/LOVEKUSH-rgb/envfix/pull/93. It is open, ready for owner review, and unmerged. Inspect its live head and CI before every follow-up; never assume a chat SHA is current.
- Latest consolidated-head CI before this handoff refresh: Tests run **51834514600** passed (frontend, browser 27/27, Python 3.10, 3.11 and 3.12); EnvFix Action run **51834514634** passed; Windows launcher syntax run **51834514607** passed. The final handoff refresh must receive a fresh CI run before merge.
- PR #93 has been marked ready for owner review. The final handoff refresh must pass CI before merge. Do not merge without explicit owner approval.

### What is implemented

The React + TypeScript + Vite workspace has ten connected routes: Overview, AI Chat, Models, Skills, Agents, Projects, Tools & Access, Evaluations, Workspace Settings, and Workflows. Existing backend APIs remain authoritative for membership, roles, workspace isolation, encrypted provider credentials, skill review, project approvals, tool grants, approvals, and durable execution.

Preserve the implemented feature set: persistent cloud/local chat; provider/model catalog and local-device pairing; Skills import, inert review, capability approval, enablement and explicit WASM execution; durable Agent tasks, checkpoints, approvals, cancellation and retry; project files/search/proposals/review; scoped tool grants and audit; bounded model evaluations; workspace membership/settings; and workflow graph/run/schedule/webhook/approval/dead-letter/metrics controls.

### Lifecycle and authorization protections verified

- Projects, Skills, Agents and Models reject stale async results after unmount, workspace changes or selected-entity changes.
- Workflows protect list, run-history, metrics, schedule, webhook, delivery, approval and mutation results. The graph editor invalidates stale loads and saves when workspace or selected workflow changes.
- Chat clears workspace-specific messages, conversations and model state on workspace changes; late catalog/history/generation results cannot overwrite the new workspace.
- Governance/Workspace Settings invalidate action results when the user navigates between sections; late invitation responses and clipboard completions cannot populate a different view.
- Server-side tenant boundaries remain tested across twelve workspace read surfaces. Browser coverage also switches between owner and member workspaces and verifies that admin controls/endpoints are recalculated.

### Browser and responsive verification

- The current Playwright suite has **27 passing tests** and runs against the built React production output through Vite preview, not the Vite development server.
- Mocked critical journeys cover Skills import/review/enable/explicit execution; Agents create/inspect/approve/cancel/retry; Projects stage/review/approve; Models health/device pairing; Tools grants/approvals; Evaluations; Workspace Settings; Workflows graph/run/schedule/webhook; Chat workspace-switch races; and delayed Governance invitation responses.
- Authentication/session restore, ten-route navigation, accessible backend errors, free-only no-paid-fallback behavior, and owner/member restrictions are covered with fixtures. CI does not make paid model generations, real webhook deliveries, or real device pairings.
- All ten routes pass mobile/tablet horizontal-overflow checks at **320, 390, 620, 768 and 900 px**. The Workflows metrics controls were adjusted to wrap/stack on narrow screens.

### Production cutover boundary

- CI builds the React app and verifies its fingerprinted assets. Playwright exercises the built output via `vite preview`.
- `scripts/verify_frontend_cutover.py` serves both `frontend/dist/` and the existing `envfix-web/` root, checks the React assets, confirms the legacy entry remains byte-for-byte unchanged, and verifies the Windows launcher still selects `envfix-web`.
- This is a **non-destructive cutover/rollback rehearsal**, not a production switch. `envfix-web/index.html` and the Windows launcher remain the active production/local entry point. Actual cutover remains deferred until the consolidated Windows/Docker release test and explicit owner approval.

### Release boundary — do not overclaim

- The first genuinely usable end-to-end release is **not yet declared ready**.
- The owner's consolidated Windows/Docker test remains outstanding: connect a verified-free model, complete a skill-backed project task, inspect its timeline and approved project change, and confirm unavailable/invalid free-model conditions never fall back to paid usage.
- Green GitHub CI does not substitute for that local product journey. Do not ask the owner to perform incremental local tests before the full product is ready.
- PR #93 is ready for owner review with its description current. Wait for explicit merge approval; only then merge, verify post-merge CI, and select the next milestone.

### Next action

Wait for the owner's explicit merge approval on PR #93. Do not merge, switch the production entry point, or begin Planner–Executor–Verifier without that approval.


---

## Current verified frontend migration status

- PR #81 merged at `5c18f51c8e85ee98a005e138cd4c9ba9e8071121`; Tools & Access, Evaluations and Workspace Settings React routes are merged. Pre-merge Tests and EnvFix action passed; post-merge Tests run `51751220621` passed across Python 3.10/3.11/3.12 and frontend.
- PR #80 merged at `4b65b8f1f1ec1fb0deb18a11cd60f6b99cc60d7c`; provider/model React hub merged with pre/post-merge CI passed.
- PR #79 merged at `643c47fdc3bd012dbdb5edc0330d2858b144cc2d`; React Projects workspace merged with post-merge CI passed.
- React routes now cover Chat, Agents, Skills, Projects, Models, Tools, Evaluations and Workspace Settings. The next React route is Workflows.
- The legacy static frontend remains the production entry point until browser-level critical-flow/security coverage, reproducible dependency lockfile and rollback validation are complete.

## EnvFix project state

Last verified update: 2026-12-25 (UTC)
Repository: https://github.com/LOVEKUSH-rgb/envfix
Default branch: `main`

## Current verified state

- Main is at `97cc77c4522100ec4305115711e63512602ca1ff` after PR #89 merged. PR #89 adds durable workspace-scoped dead-letter receipts, admin inspection and checkpoint-preserving retry; post-merge Tests run `51770627405` passed across Python 3.10/3.11/3.12 and frontend. Docker checks and backend image build ran successfully on Python 3.12; those two checks were skipped on Python 3.10/3.11.
- React includes authenticated workspace bootstrap, persistent cloud/local AI Chat, durable Agents, Skills/Marketplace, Projects, provider/Models hub, Tools & Access, model Evaluations and Workspace Settings.
- Existing backend APIs remain authoritative for workspace ownership, provider secret encryption, skill lifecycle, project proposal approvals, tool grants and durable task controls.
- On 2026-12-25, one live OpenRouter `openrouter/free` generation and one durable agent task (`090bc395-15a3-4fb2-9eda-a50d8d6dca25`) succeeded. This verifies one real free-router task, not every no-paid-fallback failure case.
- **The first usable release is not yet declared ready.** Still required on the owner's Windows machine: run a skill-backed project task, inspect its timeline and approved project change, and verify no-paid-fallback behavior under unavailable/invalid free-model conditions.
- Local Windows/Docker end-to-end testing remains deferred until the consolidated product test pass. CI success is not a substitute for that live journey.
- PR #82 merged: reusable agent workflow templates with durable manual run history.
- PR #83 merged at `57ddea040403ed51c90a47c31fd55876425c3d9b`: recurring workflow schedules. Post-merge Tests run `51756156873` passed.
- PR #84 merged at `77a5067e091ccf5421b4361b167f4a3664b60089`: authenticated workflow webhooks with hashed one-time secrets, HMAC signatures, replay-window checks, event allowlists, 24 KiB payload bounds, deduplication, delivery audit and durable AgentTask enqueue. Post-merge Tests run `51759279788` passed across Python 3.10/3.11/3.12 and React; SQLite/PostgreSQL migrations passed. Docker checks passed in Python 3.12 and were skipped in Python 3.10/3.11.
- PR #85 merged at `12f0c504c866c7eebc360c70c493f92a2f3cc660`: versioned visual graph definitions, bounded typed-node validation, React editor, revision-aware saves. Post-merge Tests run `51761850572` passed across Python 3.10/3.11/3.12 and frontend.
- PR #86 merged at `ca1bfec377afafef603023c4d6087a34e3fce85d`: durable visual workflow graph execution with graph snapshots, bounded DAG execution, per-node checkpoints, labelled conditions, task-bound approval gates and shared spend caps. Post-merge Tests run `51765412299` passed.
- PR #87 merged at `8bb91577af0480c7eb9a345a3e3d3a6adce55f30`: explicit failed-run retry in Workflows history using the existing workspace-scoped task retry API, preserving graph and node checkpoints. Post-merge Tests run `51766582485` passed across Python 3.10/3.11/3.12 and frontend.
- PR #88 merged at `e2e83d57d64ba2e8615aa79489d5e9976b2d43fb`: workflow-run approval inspection and approve/reject controls for workspace owners/admins, reusing existing task-scoped approval endpoints. Post-merge Tests and EnvFix action passed.
- Current milestone: bounded per-workflow operational metrics derived from durable runs, task events and dead-letter receipts. Work is on `feat/workflow-observability`; PR and CI status are pending.
- The first usable release is still not declared ready. The owner's Windows skill-backed project task, timeline/change review and unavailable-free-model no-paid-fallback journey remain outstanding; local Windows/Docker end-to-end testing is deferred to the consolidated test pass.

## Historical milestone notes

## Implementation milestone: Bounded project file search (PR #53 merged)

- Added authenticated project-file search for workspace members and agents, returning short line snippets from database-backed project text only.
- Search is bounded to 500 files, 2 MiB scanned text, 20 results, and a 2-120 character query; unsafe credential/environment paths are excluded through the shared path validator.
- Agent search requires the explicit workspace.projects.files.search grant and the task's selected project scope; results remain untrusted data.
- Added a project workspace search UI and regression tests for matching, query validation, workspace isolation, and agent tool access.
- Implementation is proposed on feature/agent-project-file-search; CI status is pending. Do not treat this as merged until verified.

## Product objective

Build EnvFix into a reliable AI work platform while preserving its local-first developer diagnostics CLI. The near-term user priority is one hub for discovering and using free API models without accidental paid usage.

## Completed milestone: Dedicated agent child-process execution (PR #49 merged)

- Each durable agent task runs in a spawned, killable child process, separate from the worker parent and API process.
- The worker parent retains lease heartbeats and completion ownership; it monitors persisted cancellation and lease ownership and kills the child when ownership is lost.
- Agent execution has a configurable wall-clock timeout. POSIX child processes apply configurable CPU-time and address-space limits.
- Docker Compose adds worker container CPU, memory and PID limits, drops capabilities, enables no-new-privileges and bounds temporary storage.
- Native Windows supports process isolation and timeout termination; OS-level per-child CPU/memory quotas require Docker Compose/Linux.
- This is not per-task container isolation or a general sandbox for arbitrary hostile code.
- PR #49 merged on 2026-12-24; merge commit `49aa658fd35f1a2388950be97814214d9946aeee`.
- Pre-merge Python matrix and EnvFix action checks passed; post-merge Tests run `51617633969` succeeded.

## Completed milestone: Checkpointed agent retry recovery (PR #48 merged)

- PR #48 merged on 2026-12-24; merge commit `0dabd3545eb875534426d8f40d1d890ef7ef3a99`.
- Post-merge Tests workflow run `51615837557` succeeded.
- Bounded model responses and tool results are persisted before processing/continuing; a new worker lease reuses completed checkpoints instead of repeating those completed calls.
- A pure Wasm computation can be recomputed if a process crashes after computation but before its checkpoint commits; exactly-once is not claimed for that narrow window.

## Completed milestone: Import-free WebAssembly skill execution (PR #46 merged)

- PR #46 merged on 2026-12-24; merge commit `2111da234db9407c0398e1a5c105eeff230df935`.
- Post-merge Tests workflow run `51612636547` succeeded.
- Skills may package one explicitly declared WebAssembly module. The Wasmtime runtime rejects host imports and applies fuel, memory, module, input/output and concurrency bounds.
- Manual Skill Manager execution requires an enabled, risk-clear skill, per-version admin approval and the invoking user's independent `workspace.skills.execute` grant.
- This is constrained compute, not a guarantee against Wasmtime vulnerabilities or a separate OS process boundary.

## Completed milestone: Agent-integrated WebAssembly skill calls

- Add `workspace.skills.execute` to the bounded agent tool loop.
- Only the task's selected immutable skill version can run; require manifest request, admin approval and task-owner grant.
- Use typed JSON input, the existing bounded Wasmtime runtime, cancellation checks and metadata-only audit.
- Dedicated worker isolation and checkpointed retry recovery were subsequently completed in PRs #48 and #49.

## Implementation milestone: Per-skill capability requests and approval

- Skill manifests may request only a fixed allowlist of workspace capabilities; unknown, duplicate, or unsafe declarations are rejected during parsing.
- Workspace owners/admins can approve a subset for each immutable skill version. Decisions are audited and visible in the skill manager.
- A skill-bound agent tool call requires both the selected version's approved capability and the task owner's independent workspace tool grant.
- New versions start without approvals. Skill scripts/code remain inert; no sandbox or arbitrary code execution is claimed.
- Isolated execution with resource/time limits remains pending a separately validated runtime.

## Completed milestone: End-to-End AI Workspace

- PR #37 merged on 2026-12-24; merge commit `1dde9605af5fb0e082b978ec8f5f20fd76947cfb`.
- Persistent user-owned conversations and ordered messages; cloud gateway and local Ollama chat; bounded history; conversation privacy and usage metadata.
- Pre-merge and post-merge test workflows passed across Python 3.10, 3.11 and 3.12 (322 tests per matrix job).

## Completed milestone: Reference-aware skill execution

- PR #43 merged on 2026-12-24; merge commit `2c744312da03658c8827d850ca235f6462e31835`. Post-merge Tests workflow run `51606790274` succeeded.
- Durable agent tasks select a specific immutable skill package version by its workspace skill ID.
- Agents receive the selected skill's untrusted SKILL.md guidance and a bounded index of packaged reference documents.
- The granted `workspace.skills.read` tool reads only enabled, risk-clear skill packages in the current workspace.
- Reference access is restricted to text documentation/data formats (Markdown, TXT, JSON, YAML, CSV, TOML), with path traversal rejected and each response bounded to 8,000 characters.
- Scripts and code files remain inert and are never executed. Skill declarations do not grant additional permissions.
- Tool reads are audited through the existing workspace tool audit log.

## Completed milestone: Skill version management UI (PR #44 merged; post-merge Tests passed)

- Installed skill cards expose bundled package files as inert text for review, plus version history and lifecycle audit receipts.
- Workspace admins can upload a new immutable version from the skill card; the backend enforces the same slug and stores the new version disabled for review.
- Existing versions remain unchanged; tasks continue to pin a specific skill package ID/version.
- Imported content is rendered with textContent and is never interpreted as HTML or executed.

## Completed milestone: Chat-to-Agent Skill Execution

- PR #38 merged; durable agent tasks can be launched from chat with a selected skill, optional workspace memory and bounded orchestration.
- The current agent runtime is being extended with approved WebAssembly skill calls.

## Completed milestone: Chat-to-Agent Skill Execution

- Chat can launch durable agent tasks with an enabled skill, optional workspace memory and bounded orchestration.
- Task history supports cancellation, explicit retry for failed tasks, automatic status refresh, event timeline, worker lease/heartbeat details and checkpoint inspection.
- Task creation exposes configurable step limits, memory retrieval and multi-agent orchestration. Human approval pauses inside a running plan remain future work.

## Completed milestone: Unified Provider Model Catalog

- PR #36 merged on 2026-12-24; merge commit `fe273a1215372d2dba963dc18337fdf3bffb0f5e`.
- Unified catalog aggregates configured cloud providers and paired local models with explicit pricing, capability, availability and provenance metadata.

- PR #35 merged on 2026-12-24; merge commit `ac95912c5f934a0fd9b24c73f5e4a6ce0bbc3ea9`.
- Post-merge Tests workflow run `51592195793` succeeded.
- Local Ollama token usage is recorded in the shared model usage ledger; hosted cost remains null.
- Current work: aggregate connected cloud/local models with explicit capability, pricing, availability, and provenance metadata.

## Completed milestone: Unified Local Model Gateway and Usage

- PR #35: https://github.com/LOVEKUSH-rgb/envfix/pull/35
- Merged: 2026-12-24; merge commit `ac95912c5f934a0fd9b24c73f5e4a6ce0bbc3ea9`.
- Post-merge Tests workflow run `51592195793` succeeded.
- Adds workspace model-gateway endpoint for local Ollama, stores provider-reported token counts, and records local usage with `estimated_cost_usd=null`.

## Active milestone: Unified Provider Model Catalog

- PR #34 merged on 2026-12-24; merge commit `f4662c2760092b0ae362d565982099f64114ed19`.
- Post-merge Tests workflow run `51591103835` succeeded.
- Secure outbound local agent and bounded Ollama inference are complete.
- Next: unify local calls with the model gateway and usage ledger; record Ollama token counts while keeping hosted cost explicitly unavailable.

## Completed milestone: Typed Local Ollama Inference Relay

- PR #33 merged on 2026-12-24; merge commit `408f62a279b8734341393b844bb594c365a86c3f`.
- Post-merge Tests workflow run `51360722503` succeeded.
- Secure local agent foundation is complete: one-time pairing, hashed 30-day credentials, revocation, outbound heartbeat and bounded model inventory.
- Next: typed, capability-gated local Ollama inference relay, request queue, agent polling/result submission, UI, tests and docs.

## Completed milestone: Secure Local EnvFix Agent / Ollama Connector

- PR #33: https://github.com/LOVEKUSH-rgb/envfix/pull/33
- Merged: 2026-12-24; merge commit `408f62a279b8734341393b844bb594c365a86c3f`.
- Post-merge Tests workflow run `51360722503` succeeded.
- The local agent reports health/model inventory and supports pairing, credential expiry and revocation.

## Completed milestone: Unified Local Ollama Inference Relay

- PR #34: https://github.com/LOVEKUSH-rgb/envfix/pull/34
- Merged: 2026-12-24; merge commit `f4662c2760092b0ae362d565982099f64114ed19`.
- Pre-merge Python 3.10/3.11/3.12 and EnvFix action tests passed; post-merge Tests run `51591103835` succeeded.
- Adds admin-controlled inference enablement, bounded text-only request queue, outbound agent polling, fixed-loopback Ollama execution, dashboard UI, expiry and claim lease handling.

## Completed milestone: Multi-Provider Free Model Hub

- PR: https://github.com/LOVEKUSH-rgb/envfix/pull/32
- Merged: 2026-12-23; merge commit `bacc7e4178d08ce19c1d1ac3e2dcac21c6d9ca03`.
- Post-merge Tests workflow completed successfully.
- Initial CI: Python 3.12 suite failed with 306 passed and 1 failed. Python 3.10 and 3.11 jobs were cancelled by matrix fail-fast after the 3.12 failure; they were not independently shown to fail.
- Separate EnvFix action workflow passed.
- Original failure: `tests/test_multi_provider_catalog.py::test_gemini_catalog_only_marks_published_free_tier_text_models` expected a different order from the normalizer's display-name sort.
- Correction: assert the model ID set and verify deterministic display-name behavior.
- Safety correction: Gemini's model list does not prove account/project free-tier eligibility. Do not hardcode a model allowlist as proof of free access. Gemini discovery now labels eligibility as unverified and excludes Gemini from automatic free-only routing.
- The corrected branch must pass all supported Python matrix jobs before merge.

## Platform foundations already implemented (verify code and merged PRs)

- Workspace accounts, roles, provider connections, encrypted credentials.
- Provider model gateway and usage accounting.
- OpenRouter provider connection and model catalog discovery.
- Skill package import/catalog and lifecycle review/enable controls.
- Durable task execution and worker lifecycle controls.
- Tool gateway with workspace grants, approvals and audit.
- Bounded agent read-only tool loop.
- Versioned project workspace files, staged changes and approval-gated rollback.
- Skill evaluations and bounded multi-agent orchestration.
- Cost-aware and evidence-based model routing.
- Workspace-scoped explicit memory with bounded retrieval.
- Durable workflow checkpoints and initial checkpoint-aware resumption.

These are a continuity index, not a substitute for checking the current implementation, migrations, tests, and PR history.

## Free Model Hub trust categories

1. **Verified zero-price free variant:** OpenRouter model ID ends in `:free` and live catalog prompt/completion prices are exactly zero. Still subject to rate limits and availability.
2. **Provider-managed free router:** OpenRouter `openrouter/free` selects from currently available free models. Do not add paid fallback candidates.
3. **Quota-limited/account-dependent free tier:** a provider may offer free quotas, but model listing alone cannot prove a particular key/project is eligible.
4. **Unknown price/quota:** catalog is discoverable, but no trustworthy per-model price or remaining quota is exposed. Never treat as verified free for automatic routing.
5. **Local inference:** Ollama may avoid hosted token charges but uses local hardware and requires a secure local agent/connector for cloud workspace access.

## Provider-specific boundaries

- OpenRouter: strict `:free` discovery, current zero input/output price checks, and `openrouter/free` route. Free requests are rate-limited; no paid fallback.
- Gemini: authenticated model listing is useful for discovery but does not prove project-level free quota. No automatic free-only routing until eligibility is verifiable.
- Groq: model listing does not establish per-model zero price or remaining account quota. No automatic free-only routing until verified.
- Ollama: existing CLI/local support is not secure remote desktop connectivity. Build a paired local agent before connecting cloud workspaces to local inference.

## Next milestones

1. Add provider capability verification and modality/context metadata where authoritative APIs expose it.
2. Add connection health tests, catalog caching/freshness controls, and model compatibility filters.
4. Safe free-only routing across providers only where price/quota eligibility is verifiable; no paid fallback.
5. Connection testing and usage/limit dashboards; distinguish EnvFix-observed usage from provider-reported quota.
6. Durable workflow builder and resumable agent execution beyond single model-response checkpoints.
7. Skills system: dedicated worker/process isolation, checkpointed skill-call recovery, evaluations, sharing, marketplace.
8. Production hardening: rate limits, tenant isolation, secret rotation, observability, backup/restore, deployment docs, cost controls.

## Owner preferences

- Work in large coherent milestones, not tiny tasks.
- Prefer one substantial PR and one commit per milestone where practical.
- The owner handles unavoidable GitHub merge approval; do not assume approval.
- Take initiative and retrieve repository/CI data instead of asking for pasted logs.
- Explain technical concepts simply and directly.
- Never overstate implementation, test, merge, or deployment status.

## Resume procedure

1. Read `AGENTS.md`, `PROJECT_STATE.md`, and `docs/DECISIONS.md`.
2. Check the active feature PR and current head SHA.
3. Inspect latest Actions runs for that exact head.
4. If open, retrieve failed logs and fix the root cause.
5. If merged, verify post-merge CI and advance to the next milestone.


## Project-aware agent workspace milestone (in progress)

- Chat-launched agent tasks inherit the explicitly selected project from Project Workspace.
- Granted agents can list/read bounded project text files and stage version-checked proposals through the existing change-request system.
- Staging never changes project snapshots; a separate workspace admin must approve the request.
- Project file content is untrusted data and is never executed.


## Completed milestone: Provider Connection Health Checks

- PR #40 (pending): on-demand credential/model-list checks for OpenAI, Anthropic, Gemini, Groq and OpenRouter.
- Checks use fixed provider model-list endpoints, 10-second timeouts, redirects disabled and streamed 2 MB response limits.
- No generation request is made, no model tokens are consumed, and raw credentials/provider response bodies are never returned.
- Results distinguish invalid credentials, rate limits, timeouts, provider errors, and a configured default model missing from the provider catalog.
- Admin-only endpoint and per-connection UI action; status is session-local and not represented as a persistent uptime guarantee.


## Completed milestone: Provider Connection Health Checks

- PR #40 merged on 2026-12-24; merge commit `3fb7b50a724fa86f4fd2d5d77eb4ca9332dbcfea`.
- Post-merge Tests workflow run `51601210129` succeeded.
- Admin-only on-demand model-list checks for OpenAI, Anthropic, Gemini, Groq and OpenRouter; no generation tokens consumed; credentials and raw provider responses remain private.

## Completed milestone: Strict Free-only Chat Controls

- Add explicit free-only direct-chat mode backed by server-side validation.
- Only verified OpenRouter free router or currently catalog-verified `:free` variants are eligible; no paid fallback.
- Ignore editable connection price metadata for live-verified `:free` variants and record zero hosted token price.
- PR #42 extends the same persisted, revalidated no-paid-fallback policy to durable agent tasks; the implementation is under CI review.


## Implementation milestone: Free-only durable agent execution (PR #42 open; CI passed; awaiting owner merge)

- Extend the explicit no-paid-fallback guarantee from direct chat to durable agent tasks.
- Persist the free-only policy and selected model on the durable task so the worker cannot lose the user's intent.
- Require an explicitly selected OpenRouter connection; automatic routing and non-OpenRouter providers are rejected in free-only mode.
- Verify OpenRouter free eligibility at task creation and again in the worker immediately before execution.
- Reuse the verified free model for every specialist/tool-loop model call; never add paid fallback candidates.
- Override editable provider price metadata with catalog-verified zero model-token prices for free-only task accounting.
- Surface the same free-only setting in chat-launched agent tasks and the durable task form.
- Provider rate limits, outages and account-level restrictions can still prevent completion; zero published token price is not a quota guarantee.


## Implementation milestone: Human approval checkpoints (PR pending)

- Added a task/workspace-scoped approval record bound to one saved model response and immutable tool arguments.
- Tasks can pause in `waiting_approval`, release the worker lease and resume from the same cached model response after approval or rejection.
- The task creator or workspace owner/admin can inspect requests and decide them; decisions are recorded in the task event timeline.
- The task control center displays exact requested action details and exposes approve/reject controls.
- Existing tool grants, allowlists and project-change review remain in force; rejection is passed back as a denial without invoking the requested tool.


## Implementation milestone: Granular workspace tool grants (PR pending)

- Workspace admins can grant one registered tool to one member with optional project and/or skill-package scope.
- Grants can expire automatically and can enforce a rolling 24-hour invocation cap.
- A shared backend authorization helper enforces enabled state, expiry, scope and rate limits in both direct tool-gateway invocation and durable agent tool execution.
- Grant lists, grant responses and the workspace permission UI display scope, expiry and daily cap.
- Added migration and regression tests for scope isolation, expired grants, rate limits and admin API validation.
- Invocation caps are based on persisted audit events and are application-level protections, not a strongly serialized distributed quota ledger.


## Implementation milestone: Project change review diffs (PR pending)

- Added a requester/admin-only detail endpoint for staged project changes. List responses continue to omit file contents.
- Review details show the current snapshot, proposed content, current/base versions, SHA-256, and a bounded unified diff.
- The project workspace UI exposes a Review diff action on change requests; rendered diff content is inserted as text, never interpreted as HTML.
- Approval remains a separate explicit action and is still guarded by workspace-admin role, no-self-approval, and optimistic version checks.
- Regression coverage verifies before/after content, unified diff, requester/admin access, and cross-workspace isolation. CI must pass before merge.


## Implementation milestone: Task-linked project change lifecycle (PR pending)

- Added a nullable task reference to project change requests; manual workspace proposals remain supported without a task link.
- Agent-staged project changes retain the originating durable task ID after validating task ownership and workspace scope.
- Staging, administrator rejection, and administrator application append lifecycle events to the originating task timeline with project/request identifiers and file paths (never file contents).
- Task timeline UI offers a review action for linked project-change events and displays the bounded diff using text-only rendering.
- Existing project review endpoint access rules and separate approval gate remain authoritative. CI is required before merge.


## Implementation milestone: Workspace model usage analytics (PR in progress)

- The model usage endpoint retains its existing bounded recent-request response and adds a separate rolling 1–90 day aggregate.
- Period totals, daily trends and provider breakdowns are computed server-side across the full selected period, not just the latest 50 displayed requests.
- Priced and unpriced request counts remain explicit; partial estimates are never presented as complete costs.
- The workspace model workbench displays a 30-day summary, daily token trend, provider breakdown and recent request details.
- Regression tests cover aggregate totals beyond the recent-item limit, period validation and workspace isolation.
- Hosted API cost is an estimate based on configured or verified token rates; this view does not measure local hardware/electricity costs or provider quota remaining.


## Active development milestone: Skill marketplace sharing v1 (PR preparation)

- Added publication records that reference one immutable skill package version and support workspace-only or public visibility.
- Publishing/withdrawal is workspace owner/admin-only. Publication requires an active version, a readable SKILL.md, no high-risk import flags, and an explicit rights-to-share attestation.
- Public discovery exposes listing metadata; the preview endpoint returns bounded inert SKILL.md text.
- Workspace discovery is tenant-scoped and combines public listings with that workspace's own shared listings.
- Installing copies the exact version/digest into the target workspace, disabled and pending review. Capability approvals and reviewer identity are reset; no approval is inherited.
- Withdrawal blocks new discovery/installs without changing already-installed copies.
- Personal-only private visibility, public moderation, publisher verification, ratings, abuse reporting, and licensing enforcement remain future work.
- Local Windows/Docker validation is intentionally deferred until the owner schedules the broader feature test pass; use GitHub CI and code review during feature development.


## Webhook trigger implementation milestone (PR preparation)

- Added workspace-owner/admin webhook subscription management with event-type allowlists, enable/disable, deletion and secret rotation.
- Raw bearer secrets are returned only at creation/rotation; only SHA-256 digests are persisted.
- Ingress validates a five-minute timestamp window, unique event IDs (up to 80 characters), configured event types, JSON object bodies and a 24 KiB maximum.
- Duplicate event IDs return the original delivery and do not create another durable run/task.
- Accepted events are linked to AgentWorkflowRun and submitted through the existing AgentTask path; delivery history exposes status, payload digest and run link.
- The webhook payload is untrusted workflow context and does not grant capabilities.
- API/UI tests cover enqueue/deduplication, invalid credentials, stale timestamps, disallowed events, rotation, workspace isolation and metadata redaction.
- Delivery secrets use bearer authentication plus an HMAC-SHA256 signature over the timestamp and raw body; the server stores only the secret digest. Provider-specific HMAC adapters, distributed ingress rate limiting, automatic delivery retries/dead-letter handling remain future work.


## Implementation milestone: Durable workflow dead-letter queue (in review)

- Adds one durable dead-letter receipt per AgentTask when operational attempts are exhausted or a worker lease expires on the final attempt.
- Intermediate retryable failures, cancellation and explicit approval rejection do not enter the queue.
- Failure receipt and task event are committed atomically with terminal failure; common credential formats remain redacted.
- Workspace owners/admins can inspect recent receipts and retry open entries through the existing same-task retry path. Checkpoints remain immutable and reused; a later terminal failure reopens the same receipt.
- Local Windows/Docker end-to-end testing remains deferred until the consolidated product test pass.


### Agent lifecycle hardening — implementation in PR #93

- Added monotonically increasing request identities for Agents task-list refresh and task-detail loads; late responses from an older selection are ignored.
- The five-second polling loop now reads the current selected task from a ref rather than restarting its interval on every selection change.
- Component cleanup invalidates pending list/detail requests when the workspace view is left or the component is unmounted.
- Added a mocked browser journey covering failed-task retry, durable task creation, execution timeline/checkpoint inspection, explicit approval and cancellation. It queues tasks only; no model/provider execution occurs in browser CI.
- Status: implementation and browser test in PR #93; latest verified head `f5cad61c1da9075e8d062130d03e0ee5daeb12ae` passed all five Tests jobs and the EnvFix action.


### Tools & Access lifecycle — implementation in PR #93

- Added request identity guards to the shared Governance workspace data refresh and mutation wrapper. Stale list results and completions after unmount are ignored; async invitation, workspace creation, and evaluation callbacks check component liveness before updating local state.
- Added mocked browser journeys for scoped member grants (project + skill), expiry and daily cap, grant disable, approval approve/deny, and regular-member restrictions.
- The member journey asserts admin-only grants/audit endpoints are never requested by a member-role page.
- Status: implementation and browser coverage in PR #93; latest head `11cd8363d8cc78434e49ec94ae0f494e92ff2906` passed all five Tests jobs and the EnvFix action.


### Evaluations lifecycle — implementation in PR #93

- Added a mocked browser journey for enabled provider selection, explicit prompt and expected-text/JSON checks, spend and token caps, and partial results with unknown final cost.
- The browser test asserts no direct provider-host requests occur; no model generation or provider charge is made in CI.
- Member-role journey confirms that users can inspect history but cannot submit model evaluations.
- Evaluation refresh now drops selections for providers that are no longer enabled, and submission revalidates enabled connections, the three-provider limit, and a non-empty prompt.
- Status: implementation and browser coverage in PR #93; latest verified head `f5cad61c1da9075e8d062130d03e0ee5daeb12ae` passed all five Tests jobs and the EnvFix action.


### Workspace Settings lifecycle — implementation in PR #93

- Added mocked browser journeys for owner invitation creation and clipboard copy, removing a non-owner member, creating a workspace, and masking/hiding the one-time team key.
- Member-role journey confirms members can inspect membership but receive no invite/remove/create controls and make no admin mutation requests.
- Invitation and workspace creation callbacks remain guarded after component unmount; clipboard completion now checks component liveness before updating status.
- Status: implementation and browser coverage committed in PR #93; CI verification pending for the updated head.


## Active milestone B implementation details

- Attachment bytes are private database blobs; responses expose opaque IDs, verified MIME, size, SHA-256, processing state and bounded preview, never a storage path or public URL.
- Server limits: 10 MiB documents, 5 MiB images, 100 PDF pages, 2,000 CSV rows, 120,000 extracted characters/file, 20 attachments/conversation, five selected attachments/message, 10 MiB aggregate image bytes/message and 50 MiB stored attachments/user.
- Every upload/list/delete and generation selection is authorized against the authenticated user, workspace membership, conversation ownership and attachment ownership.
- Document text is appended to the final user turn as a clearly labelled untrusted source block. Aggregate document context is capped at 80,000 characters and included in preflight cost estimation.
- Vision is enabled only for exact provider/model pairs in a deliberately narrow allowlist. The allowlist is mirrored in backend and frontend; backend validation is authoritative. Unsupported/unknown models and local Ollama reject image context. OpenAI-compatible, Anthropic and Gemini use their respective native image structures.
- Current image support should be expanded only after verifying exact provider/model support and adding corresponding tests. Do not infer vision capability from a provider name.
- No merge or deployment until the owner approves after implementation, CI, and release verification.


---

## Product vision checkpoint — Independent AI Operating System (2026-12-26)

The owner has selected **Independent AI Operating System** as EnvFix's long-term direction: combine AI freedom (provider/model independence, open-weight options, user control and portability) with a universal AI work environment (chat, coding, research, agents, automation, skills and managed compute). Product promise: **Your AI. Your Infrastructure. Your Control.**

This is strategic direction, not a claim that the capabilities below are implemented.

### Durable product requirements

- Preserve the original developer diagnostics/CLI and all existing completed functionality.
- Build on the existing in-product, repository-style skills ecosystem inspired by https://github.com/IdentityCop/car-negotiation-skill. The owner explicitly wants broad, self-contained skills available inside EnvFix—not merely external skill links. Preserve import/review/versioning/capability approval/evaluation/activation/rollback/marketplace and safe execution boundaries.
- Add a foundational, model-independent Continuity Engine: episodic, semantic, procedural, project and decision memory; isolated personal/work/project/team scopes; provenance, timestamps, confidence and versioning; conflict/supersession detection; hybrid retrieval; project checkpoints; task receipts; model-to-model handoffs; inspect/correct/export/delete controls. Never invent missing context.
- Evolve the Intelligence Engine with model discovery, task-based routing, capability awareness, cost/token optimization, quality evaluation, user override and safe provider alternatives.
- Add a provider-neutral Managed Compute Engine: optional local inference plus managed cloud inference through multiple GPU providers; automatic deployment/lifecycle management; budget caps, cost attribution and idle shutdown. Users should not need their own GPU. Do not rely on free notebook sessions for production workloads.
- Strengthen the Agent Operating System with Planner–Executor–Verifier, acceptance criteria, durable checkpoints, cancellation/recovery, multi-agent coordination, approval gates, task receipts and handoff.
- Expand the Knowledge/Research Engine with authorized connectors, project-aware retrieval, grounded citations and evidence verification.
- Strengthen Trust/Governance with scoped permissions, isolated memory, secret protection, sandboxing, approvals, audit, backup/restore and deletion.
- Add Portability through documented export/import for memory, conversations, projects, skills, prompts and workflows.
- Preserve further opportunities: AI task receipts, session handoff, quality laboratory measuring correctness and cost per successful task, transparent AI economics, isolated memory spaces, and opt-in privacy-preserving feedback.

### User pain points to design against

Model choice confusion; agents that fail to finish or verify; forgotten context; opaque/unpredictable costs; local model setup and hardware barriers; fragmented information; hallucinations and unreliable citations; unsafe agent actions; multi-agent handoff difficulties; and vendor lock-in.

### Current execution boundary

The active engineering milestone remains Chat milestone B on feat/chat-file-attachments-multimodal, PR #98. It remains unmerged pending owner approval. Do not let this new strategic vision silently replace or interrupt the active milestone. After it is resolved, conduct a consolidated architecture gap analysis and sequence the next milestone. Keep deployment deferred. Check the live branch, PR, CI and actual files before treating any historical status as current.
