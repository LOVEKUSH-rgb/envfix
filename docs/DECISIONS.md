# Architecture and product decisions

Update this file when a durable decision changes.

## Product

- EnvFix is a developer reliability and AI work platform, not only a chat UI or model proxy.
- Preserve the local-first diagnostics CLI.
- Skills, agents, routing, memory, workflows, and tools share workspace permissions, audit, and execution controls.

## Git collaboration

- Prefer one substantial milestone PR and one commit where practical.
- Bundle backend, frontend, tests, and docs when they form one feature.
- Use feature branches; never write directly to `main`.
- Verify CI and merge status from GitHub.

## Provider routing and cost

- A free-only request must never silently fall back to paid inference.
- Distinguish zero-priced variants, provider-managed free routers, account-dependent free quotas, unknown pricing, and local inference.
- OpenRouter `:free` variants must be checked against live catalog prices.
- OpenRouter `openrouter/free` is a provider-managed free-only route. Do not append paid fallback candidates.
- Gemini/Groq catalog visibility is not proof of account-specific free eligibility.
- Zero estimated token price does not mean unlimited availability; free tiers have rate limits.
- EnvFix-estimated usage and provider-reported quota are separate metrics.

## Local inference

- A cloud backend cannot reach the developer laptop's `localhost`.
- Do not expose Ollama directly to the public internet.
- Prefer a paired local EnvFix agent with authenticated outbound connection, allowlisted capabilities, revocation, and audit.

## Skills and tools

- Imported skills and model-generated instructions are untrusted.
- Importing a skill must not execute it.
- Tool permissions are workspace-scoped and least-privilege.
- Destructive/external side effects require explicit approval and audit.
- Agent execution should be bounded, cancellable, resumable, and observable.
- Visual workflow graphs execute as bounded DAGs inside one durable AgentTask lease. Graph definitions are snapshotted at trigger time; completed nodes and agent model/tool results are checkpointed immutably. Conditions use a tiny non-evaluating comparison grammar, approval nodes reuse task-bound human approvals, and all downstream model calls retain the original provider/free-only/spend policies.

## Project memory

- The repository is the durable project memory.
- `AGENTS.md` defines how an agent starts and works.
- `PROJECT_STATE.md` records verified current status and next actions.
- `docs/ROADMAP.md` records planned milestones.
- This file records architectural decisions.
- Update these files in milestone PRs; do not rely on chat history alone.


## Secure local agent

- Local devices initiate outbound HTTPS; the cloud never attempts to access the user's localhost.
- Pairing codes are single-use and expire after 10 minutes; raw codes are not stored.
- Device credentials are stored server-side only as hashes, expire after 30 days, and can be revoked by workspace owners/admins.
- The first agent release is read-only: it checks the fixed Ollama loopback endpoint and reports model names. It accepts no cloud commands and opens no inbound port.
- Inference relay must use a typed request protocol, explicit workspace permissions, strict bounds, and audit before being enabled.

 
## Local inference relay

- Only workspace admins may enable local Ollama inference on a paired device; workspace members may submit bounded text requests after enablement.
- The local agent polls the cloud over its existing outbound authenticated connection; the cloud never opens a connection to the developer's machine.
- The agent accepts only typed inference jobs and calls a fixed Ollama loopback endpoint. It does not accept arbitrary URLs, shell commands, files, skills, or tools.
- Only models reported by that paired device's latest heartbeat may be requested.
- Prompt/system/output sizes, output token count, request lifetime, and claim lease are bounded.
- Prompts are user data and are not written to audit summaries; requests remain in the database while queued. The UI discloses that prompt text is sent to the paired computer.
- Revocation invalidates the device credential. Capability disable prevents further jobs from being claimed.


## Local model usage accounting

- Local Ollama calls appear in the same workspace model usage ledger as hosted providers, under provider `ollama` and the device-reported model ID.
- Ollama-reported prompt/evaluation token counts are recorded when present; missing values remain zero and are not fabricated.
- Hosted API cost is `null` for local calls. EnvFix must not label local inference as zero total cost: hardware/electricity cost is not measured.
- The model gateway exposes a typed local generation request and status endpoint; the paired local agent remains the only component that contacts the fixed loopback Ollama endpoint.


## Unified model catalog metadata

- The workspace catalog aggregates enabled cloud connections and active paired local Ollama inventory.
- Catalog entries carry source/provenance and availability status; a provider discovery failure is reported as a per-connection warning instead of failing the entire catalog.
- Capability values are nullable. Unknown is not the same as unsupported; only populate facts supplied by an authoritative provider catalog.
- Workspace-entered token prices are labeled configured, not independently verified.
- Only current OpenRouter `:free` variants with exact zero prompt and completion prices are labeled verified zero-price. Gemini account eligibility and Groq price/quota remain unknown.
- Local Ollama entries expose device state and admin-enabled inference capability; local hardware/electricity costs are not measured and are never labeled zero-cost.


## Agent project workspace integration

- Agent tasks may carry one explicit project_id; project tools are constrained to that project and workspace.
- Agents may list/read bounded text files and stage proposals through WorkspaceChangeRequest only.
- Staging never changes project snapshots; a different workspace admin must approve, and requesters cannot self-approve.
- Project file contents are untrusted. Credential/environment paths, traversal, duplicate paths, stale versions and oversized changes are rejected.
- Agent project tools require explicit per-user workspace grants and produce audit events.


## Provider connection health

- Test saved provider credentials through fixed model-list endpoints only; never send a prompt or generate tokens for a health check.
- Health checks are on-demand, workspace-admin-only, time-bounded, redirect-disabled and response-size-bounded.
- Return only normalized status and model availability metadata; never expose credentials or raw provider response bodies.
- A successful model-list response proves credential acceptance and catalog visibility at that moment, not quota remaining, billing status, or generation success.


## Free-only direct chat boundary (2026-12-24)

- Explicit `free_only` requests are server-validated and restricted to OpenRouter's provider-managed free router or a currently live-catalog-verified `:free` variant.
- Verified `:free` variants use catalog-proven zero prices even if connection metadata contains non-zero editable prices.
- No paid fallback is permitted. Direct chat and durable agent tasks now have explicit server-enforced policies; evaluations and other model execution paths remain outside the guarantee until separately constrained.


## Free-only durable agent execution (2026-12-24)

- Persist the user's free-only choice and model override on the durable task record; do not infer the policy from UI state at worker time.
- Free-only agent tasks require an explicitly selected OpenRouter connection and openrouter/free or a live-catalog-verified :free variant. Automatic routing is disabled because existing quality/cost routing is not a free-eligibility proof.
- Revalidate the chosen model in the worker immediately before its first model call. If it is no longer in the live free catalog, stop without a provider generation request.
- All orchestration specialist calls use the same verified model. There are no paid fallback candidates.
- For verified free-only tasks, use catalog-proven zero token prices rather than editable connection rates; provider quota and availability remain outside this guarantee.


## Reference-aware skill execution

- Durable tasks select a specific immutable skill package row/version; agent runtime reads that exact package ID.
- The selected skill's SKILL.md is injected as untrusted guidance, while bundled reference files are indexed and read on demand through the existing explicitly granted `workspace.skills.read` tool.
- Only enabled, risk-clear skills in the same workspace are readable by an agent.
- Skill references are limited to UTF-8 text documentation/data extensions (Markdown, TXT, JSON, YAML, CSV, TOML); paths are relative and traversal is rejected.
- Each reference response is bounded to 8,000 characters; the prompt includes at most 40 reference paths.
- Package scripts, source code, shell commands and binaries remain inert. No skill manifest declaration can grant tool permissions; workspace grants and runtime allowlists remain authoritative.


## Skill version lifecycle UI

- Skill versions are immutable records; publishing a new version never overwrites an existing package.
- New versions begin disabled and require explicit review/enablement. Existing enabled versions remain unchanged until an administrator changes their state.
- The workspace UI displays package contents as text only and must not interpret imported HTML, scripts, or code.
- Agent tasks pin the selected skill package ID, so later imports do not silently change an already-created task.


## Skill capability review boundary

- Skill packages may request only a fixed allowlist of registered workspace capabilities; unknown, duplicate, non-string, or oversized declarations are rejected at import.
- A workspace owner/admin may approve a subset for that exact immutable skill version. The decision is audited and stored on the version; new versions start with no approvals.
- A skill-bound agent tool invocation requires both the version's approved capability and the task owner's independent workspace tool grant.
- A capability manifest is a request, not executable code or an ambient grant. No shell, arbitrary network, filesystem, or secret capabilities are available.
- Skill scripts and code remain inert. This review layer is not a sandbox; isolated execution with resource/time limits remains a separate security milestone.


## Initial isolated WebAssembly skill runtime (2026-12-24)

- The first executable skill runtime supports WebAssembly modules only. Python, shell, native binaries and other scripts remain inert.
- A package must declare one `runtime: {type: wasm, entrypoint: path.wasm}` and request `workspace.skills.execute`.
- Execution requires an enabled, risk-clear skill, workspace-admin approval for that immutable version, and an independent enabled workspace tool grant for the invoking user.
- Modules with any imports are rejected. No WASI linker or host functions are provided: no filesystem, network, environment, clock, subprocess, secrets or provider credentials.
- Runtime limits: 2,000,000 Wasm instruction fuel, 16 MiB linear memory, 512 KiB module, 16 KiB input/output, and two concurrent module executions per API process.
- WebAssembly reduces the exposed host surface but is not a guarantee against runtime vulnerabilities. Keep Wasmtime patched; adding host imports requires a separate security review.


## Agent-integrated WebAssembly skill calls (2026-12-24)

- The durable agent tool loop may call `workspace.skills.execute` only for the task's explicitly selected skill package version.
- The skill must be enabled and risk-clear, declare `workspace.skills.execute`, have that capability approved for this immutable version by a workspace admin, and the task owner must independently hold an enabled workspace tool grant.
- The model may supply only one bounded JSON object under the `input` key. It cannot choose another skill ID, entrypoint, module path, or host capability.
- Execution reuses the import-free Wasmtime runtime and its fuel, memory, module, input, output and concurrency limits. Cancellation is checked immediately before and after execution; the runtime call itself is synchronous and cannot be interrupted mid-instruction.
- Audit records include skill ID, runtime, output key names and success/failure type only; input values and output values are not copied into audit metadata.
- At initial integration, execution still ran in the worker process; the later Dedicated agent child-process execution decision below records the subsequent process-isolation boundary. Per-task containers and tenant-level quotas remain future hardening.


## Agent task control center

- Durable tasks expose a live status view backed by the workspace-scoped task API; the UI refreshes active task state periodically while the page is visible.
- Task creators can inspect the append-only event timeline, worker lease/heartbeat metadata, final result and committed checkpoints.
- Retry remains an explicit user action for failed tasks only; the backend remains authoritative for creator/admin authorization and checkpoint reuse.
- Cancellation remains a request to the worker, not a promise of instantaneous termination. The child-process supervisor enforces the cancellation boundary.
- Task creation exposes max agent steps, optional workspace-memory retrieval and bounded multi-agent orchestration; budget and free-only policy remain enforced server-side.
- Human approval pauses within an agent's own plan are a separate future capability; this UI milestone does not imply that capability exists.


## Durable agent approval checkpoints (2026-12-24)

- A model may request an explicit approval checkpoint for one allowlisted tool and bounded JSON arguments. The summary and exact argument payload are persisted and displayed before a human decision.
- Approval is bound to the task, workspace and saved model-response step. A decision cannot be changed after it is recorded.
- Only the task creator or a workspace owner/admin may approve or reject. Decisions are audited; approval alone never bypasses the tool's existing workspace grants or runtime allowlist.
- A pending request pauses the task and releases the worker lease. Approval requeues the task; the worker reuses the saved model response rather than paying for a duplicate model call.
- Rejection is returned to the model as a denial result; the requested tool is not invoked. Existing project-change review remains a separate final application gate.
- Approval checkpoints are not an exactly-once guarantee for arbitrary side effects. Tool idempotency and scoped permissions remain required.


## Granular workspace tool grants (2026-12-24)

- A workspace tool grant remains scoped to one user and one registered tool, and may additionally be restricted to one project and/or one immutable skill package version.
- Grants may have an expiry timestamp and a rolling 24-hour invocation cap. Blank limits mean no expiry or no explicit cap; admins can revoke the grant at any time.
- Both the direct tool gateway and durable agent tool runtime call the same backend authorization helper before executing a tool. UI-only restrictions are never trusted.
- Project and skill scope targets must exist in the same workspace. Project scope is accepted only for project tools; skill scope only for skill read/execute tools.
- Invocation caps are calculated from persisted tool-audit events over the preceding 24 hours. This is an auditable application-level limit; highly concurrent requests may race before their audit commits, so it is not a hard distributed quota ledger.
- Grant changes are audited without storing secrets. Existing skill-version approvals, per-user grants, task approval checkpoints and final project-change review remain independent gates.


## Project file search

- Project search runs only against the selected workspace project's database-backed text snapshots; it never searches the host filesystem.
- Search requires an authenticated workspace member and an explicit project ID, uses a bounded query, scans at most 500 files / 2 MiB of text, and returns at most 20 short line snippets.
- Credential/environment paths rejected by the shared project path validator are excluded. Search results are untrusted project data and must not be treated as instructions.
- Agent search requires its own project-scoped workspace tool grant and is audited like other agent tools.


## Project change review diffs (2026-12-24)

- Staged file contents are omitted from change-request list responses and returned only by a project/workspace-scoped detail endpoint to the original requester or workspace owner/admin.
- Review responses expose before/after text and a bounded unified diff; the frontend renders all returned content as text, not HTML.
- A diff is informational only. Applying changes still requires the existing separate admin approval, no-self-approval rule, and version-conflict checks.


## Task-linked project change lifecycle (2026-12-24)

- Agent-originated project change requests retain a nullable reference to their originating durable task; manual project proposals remain unlinked.
- The agent runtime verifies that the linked task belongs to the same workspace and was created by the invoking user before attaching it.
- Proposal, rejection, and application events are appended to the task event stream in the same database transaction as the corresponding change-request state transition.
- Task timeline metadata contains identifiers, status, and file paths only; proposed file contents remain available solely through the existing requester/admin project-change detail endpoint.
- Timeline diff previews are rendered as text and do not apply changes or bypass the workspace-admin approval policy.


## Single active skill version and rollback (2026-12-25)

- For each `(workspace_id, skill slug)`, at most one immutable package version may be enabled at a time.
- Activating a version automatically deactivates any other enabled version of the same skill in that workspace. Reactivating an older immutable version is the rollback operation; package contents and per-version capability approvals are never copied or overwritten.
- Workspace owner/admin authorization and explicit acknowledgement of untrusted package content remain required for activation.
- A database partial unique index is the cross-process invariant. The migration deterministically keeps the most recently created enabled version when repairing legacy duplicate-active rows.
- Activation/deactivation events are recorded in the skill audit history. Agent tasks continue to pin the exact skill package ID/version they selected; activation changes affect future selection, not the immutable package content.


## Skill marketplace publication and installation (2026-12-25)

- A publication references one exact immutable SkillPackage version; it never points at a mutable slug alias or copies package contents into the listing.
- Workspace listings are visible only to members of the source workspace. Public listings are discoverable in the public marketplace. An unshared package remains in its existing workspace library.
- Only a workspace owner/admin may publish or withdraw a listing. Publishing requires an active version, a readable SKILL.md, no high-risk import flags, and an explicit attestation that the publisher has the right to share it with the selected audience; the attestation is recorded in the lifecycle audit metadata.
- Public catalog responses expose metadata only; the separate preview endpoint returns a bounded SKILL.md as inert text.
- Installing a publication copies the exact digest/version into the target workspace, disabled and pending review. Capability approvals and reviewer identity are reset; the target workspace must independently review and grant capabilities.
- Withdrawal prevents future discovery and installs but does not remotely modify or delete existing workspace copies.
- Marketplace publication is not a safety, ownership, licensing, or quality certification. Personal-only private visibility, publisher verification, moderation, abuse reporting, ratings, and licensing enforcement remain future work.



## Personal-only private skill listings (2026-12-25)

- A skill creator may mark their own reviewed, enabled immutable version as a private marketplace listing; workspace admins may also manage private visibility.
- Private listings are visible only to the publishing user in marketplace discovery and preview. They are excluded from the public catalog and cannot be installed by another workspace.
- This controls marketplace discovery only. Skill packages remain visible in the source workspace's shared skill library; this is not personal-only storage or confidentiality from workspace members/operators.
- Private marketplace visibility does not require a public-sharing rights attestation. Workspace/public sharing retains the explicit rights acknowledgement and workspace-admin gate.


## Incremental React frontend migration (2026-12-25)

- The new frontend migration target uses React, TypeScript, and Vite, with a typed route catalog and automated Node-based checks.
- Migration is incremental: the existing static frontend remains the production entry point until each replacement feature is behaviorally and security tested.
- Do not use an iframe or unsafe HTML injection as a shortcut to claim the legacy app has been migrated. Port feature behavior into typed components and preserve existing API/auth/session and permission boundaries.
- The React foundation preview is isolated and must not imply that live workspace functionality is connected. The final cutover requires feature parity, browser-level critical-flow tests, and a rollback path.


## React authentication and workspace bootstrap (2026-12-25)

- The React auth client preserves the existing `envfix-api-base` meta configuration contract: explicit origin first, loopback-only HTTP default for local development, and HTTPS for remote API origins. API URLs may not contain credentials, path, query, or fragment.
- Access tokens remain in tab-scoped `sessionStorage` using the existing `envfix_token` key; they are sent only in the Authorization bearer header. Do not migrate tokens to localStorage, URL parameters, or browser-readable persistent cookies.
- Registration, login, email verification, password recovery, invitation acceptance, session restoration, logout, and workspace overview call existing API routes. Backend authentication, role, membership, and tenant authorization remain authoritative.
- The React app is not the production entry point yet. Preserve the static app until feature parity, browser-level critical-flow coverage, and rollback checks are complete.


## React invitation restoration and async lifecycle (2026-12-25)

- A pending workspace invitation is accepted after session restoration as well as immediately after a successful login or registration; the backend remains authoritative for token expiry, invited-email matching, membership limits, and authorization.
- Invitation query parameters are removed only after acceptance succeeds. Other query parameters and the hash route are preserved. Failed invitations remain in the URL for retry or account switching, and an invitation failure does not discard an otherwise valid session.
- Async workspace loads check the active effect/component lifecycle before writing React state. Unmounted or superseded restoration work must not update the UI.


## React persistent AI Chat (2026-12-25)

- The React Chat page uses existing workspace-scoped conversation, unified model catalog, cloud model gateway, and queued local inference APIs; provider secrets are never sent to the browser.
- Conversation ownership, workspace membership, provider-connection access, owner/admin cloud-generation authorization, local-device capability checks, and free-only eligibility remain enforced by the backend.
- Free-only mode selects the OpenRouter provider-managed free router and never offers a paid fallback. Model labels preserve verified-zero-price, configured-price, unknown-price, and local-hardware-not-metered distinctions.
- Local inference remains an asynchronous request to a paired outbound-connected device; the UI polls bounded request status and does not claim hosted cost or local electricity cost.
- Chat messages and model responses are rendered as plain text. The React migration does not execute model output or import untrusted content as code.
- The static production entry point remains unchanged until all feature migrations, browser-level critical-flow tests, and rollback checks are complete.


## React durable Agents workspace (2026-12-25)

- The React Agents page calls the existing workspace-scoped task, provider, skill, project, checkpoint, approval, cancellation, and retry APIs; it does not introduce a parallel task backend.
- Task creation sends a fresh idempotency key and preserves the backend contract for provider selection, auto-routing, free-only mode, budget estimates, step bounds, memory, orchestration, skill selection, and optional project context.
- Free-only tasks require an explicitly selected OpenRouter connection; the UI blocks automatic routing in this mode and the backend remains authoritative for live zero-price verification and no-paid-fallback enforcement.
- Task status polling is bounded to a five-second interval while the page is visible. Task events and checkpoints are read from the existing durable records; the UI does not infer completion from a queued response.
- Approval decisions display the exact requested action arguments and call the task-bound approval endpoint. Workspace membership, task ownership, admin role, immutable approval decisions, and tool grants remain enforced by the backend.
- The React Agents page is not a production cutover. Preserve the static frontend until remaining feature migrations and browser-level critical-flow/security tests are complete.


## React skill library and marketplace (2026-12-25)

- The React Skills route uses existing authenticated workspace skill APIs and the public built-in catalog; it does not introduce parallel package storage or authorization.
- ZIP/`.skill` uploads and GitHub repository imports remain server-validated and bounded by the existing 5 MB archive limit. Package instructions/files and marketplace previews are rendered as inert text.
- Curated catalog and marketplace installation always creates a disabled, pending-review workspace copy. Installation never copies capability approvals or reviewer identity.
- Enabling a package requires explicit acknowledgement that imported content is untrusted; the backend enforces owner/admin role, high-risk flags, and one active immutable version per workspace skill slug.
- Capability approvals are a separate admin review step and may include only capabilities requested by that exact immutable version. Workspace tool grants remain an independent authorization boundary.
- Manual WebAssembly execution is an explicit user action against a selected enabled version. The backend enforces WASM-only import-free runtime, dual approvals, input limits, resource bounds, and audit receipts. The UI never auto-executes package scripts or instructions.
- Private marketplace visibility is creator/admin scoped; workspace/public publication requires admin role and explicit rights attestation. Previewed content is bounded inert text; installs preserve digest/provenance and require fresh target-workspace review.
- The React Skills page does not imply production cutover. The static frontend remains in place until feature parity, browser-level critical-flow tests, and rollback checks are complete.


## Recurring agent workflow schedules (2026-12-25)

- A workflow may have at most one recurring schedule. Intervals are bounded to 15 minutes through 30 days; schedule creation and changes reset the next occurrence from the current time.
- Only workspace owners/admins manage schedules. Disabling a workflow automatically pauses its schedule; re-enabling a workflow does not reactivate it implicitly.
- The worker claims an occurrence with a conditional next_run_at update and a unique schedule-occurrence idempotency key. A pending workflow run is committed before its normal AgentTask is enqueued.
- Pending scheduled submissions are recoverable after worker restarts by reusing a deterministic AgentTask idempotency key. Scheduled runs use the same create_task validation and existing durable execution path; there is no separate provider execution implementation.
- Missed intervals are coalesced rather than replayed as a burst. Submission failures are recorded for operator review and are not retried indefinitely.
- Webhook/event triggers and visual graph execution require separate milestones and security review.


## Durable task dead letters

- A terminal operational failure is recorded as one workspace-scoped dead-letter receipt per durable AgentTask when worker attempts are exhausted or its lease expires on the final attempt.
- The receipt is created atomically with the task's terminal failure and audit event; retryable intermediate failures, explicit cancellations and approval rejections are excluded.
- Workspace owners/admins can inspect receipts. Manual retry reuses the same task and immutable checkpoints, marks the receipt retried, and reopens that same receipt if a later attempt cycle fails terminally. Dead-letter handling does not imply new-run replay or exactly-once execution.



## Workflow operational metrics (2026-12-25)

- Workflow metrics are derived from existing workspace-scoped AgentWorkflowRun, AgentTask, AgentTaskEvent and dead-letter records; no parallel metrics store or execution system is introduced.
- The API limits the requested time window to 1–90 days and detailed aggregation to the latest 500 runs. Responses disclose the sampled count and truncation flag.
- Status counts, success rate and average duration use the sampled runs; success rate considers terminal succeeded/failed/cancelled tasks only, and duration uses tasks with both start and completion timestamps.
- Event counts expose event type and count only, never event payloads, prompts, model output or credentials. Dead-letter counts include open receipts associated with sampled workflow tasks.
- Workspace membership is checked server-side for every metrics request. Metrics are operational indicators, not billing/quota or exactly-once guarantees.


## React frontend lifecycle and non-destructive cutover rehearsal (2026-12-25)

- Every React workspace feature now invalidates asynchronous state updates on unmount, workspace transition, or relevant selection/section changes. Chat also clears workspace-scoped conversations, messages, model options and warnings during a workspace switch.
- Browser regressions deliberately delay prior-workspace chat responses and prior-section invitation responses to prove that stale completions cannot update the current view. Owner/member workspace switching verifies that admin-only controls and requests follow the selected workspace role.
- Playwright runs against the built Vite production output. CI serves the React build and the existing `envfix-web/` root independently, verifies fingerprinted React assets and confirms the legacy entry point remains unchanged.
- This rehearsal is not a production cutover. The Windows launcher continues to serve `envfix-web/`; actual entry-point switching remains deferred until the consolidated Windows/Docker release test and explicit owner approval.


## Planner–Executor–Verifier orchestration (2026-12-26)

- Opt-in durable tasks use three stages: Planner creates a bounded structured plan, Executor produces the deliverable against it, and Verifier checks the result against the original task and plan criteria.
- Verifier may request at most one bounded Executor revision. Remaining issues are marked needs_review; malformed verifier output is unverified, never success.
- Stages receive no tools, shell, filesystem, browser, network or external-app capabilities. Existing task execution/tool authorization remains the only capability boundary.
- Stage calls retain the selected provider/model, cancellation checks, free-only revalidation, shared spend limit and durable response checkpoints. No paid fallback is introduced.
- Structured plan, stage reports and verification result are returned in the durable task result. This is bounded model orchestration, not arbitrary-code execution or a guarantee of factual correctness.


## Planner–Executor–Verifier model boundary hardening (2026-12-26)

- PEV stages use a dedicated text-only system policy, not the ordinary agent system policy that describes workspace tools and approval requests.
- Stage prompts and system policy both state that no tools, functions, shell, filesystem, browser, network, MCP or external-app access is available.
- This is defense in depth: the PEV callback exposes no tool dispatcher, and its stage-specific system policy must not advertise capabilities that are unavailable in that execution path.
- The Agents workspace renders plan steps, success criteria, planning risks, verifier status/findings and expandable stage reports as escaped text. It must state that model verification is advisory, not a factual guarantee.


## Isolated React preview hosting

- Host the React application as a separate Vercel project rooted at `frontend/`; do not switch, overwrite, or proxy the current `envfix-web/index.html` production entry point as part of preview deployment.
- The public API origin may be supplied as the Vite build-time variable `VITE_ENVFIX_API_BASE`. It is configuration, not a credential. Provider keys, session tokens, signing secrets and database credentials must never be placed in frontend build variables.
- A frontend-only preview is not a functional production release. Authenticated workspace journeys require a deployed HTTPS API with explicit CORS allowlisting for the preview origin.
- Do not share a preview URL until the deployment exists and its returned URL and basic page load have been verified.


## 2026-12-26 — EnvFix frontend visual identity and usability direction

**Decision:** Redesign the React workspace as a coherent, approachable developer product instead of polishing the existing generic dark dashboard.

**Design principles**
- Explain product concepts in plain language. Each route must make its purpose and next useful action apparent.
- Use page-specific information architecture; do not force Chat, Models, Skills, Agents, Projects, Tools, Evaluations, Settings and Workflows into one repeated card template.
- Prefer warm, restrained surfaces, readable typography, clear hierarchy, deliberate whitespace and accessible contrast.
- Use motion sparingly and respect reduced-motion preferences. Keep the interface responsive and usable without animation.
- Introduce Three.js / React Three Fiber only for a purposeful interactive experience that adds understanding, with a lightweight fallback and no performance penalty to core workflows.
- Preserve existing APIs, authorization checks, credential handling, and feature behavior during visual refactoring.
- Keep the React app isolated from the legacy production entry until the complete product is tested and the owner explicitly approves cutover.

**Acceptance:** All ten routes reviewed at desktop and mobile widths; onboarding and primary actions understandable to a first-time user; no regression in typecheck, unit tests, build, browser tests, or backend-connected flows; owner visually accepts the result. A successful build or mocked browser suite alone does not count as visual acceptance.


## React frontend visual system (2026-12-26)

- The isolated React frontend uses a shared, warm-neutral, editorial visual system in `frontend/src/design-system.css`, imported after the legacy feature stylesheet. Keep the existing feature styles as a compatibility layer while the new shared layer normalizes shell, typography, surfaces, controls, status feedback, and responsive behavior.
- The visual system must not alter backend authorization, workspace scoping, provider-secret handling, or model execution policy. UI status and pricing copy must remain grounded in server-returned data.
- Prefer CSS and existing browser primitives over adding animation/3D dependencies without a clear interaction benefit. Honor keyboard focus, reduced motion, and narrow-screen usability.


- Page-specific follow-up in the React visual system covers provider/model usage summaries, skill catalog/detail/event states, agent orchestration and verification reports, project file/revision/review surfaces, governance risk and check states, and workflow schedule/webhook/run/graph controls. Keep these as CSS-only presentation changes unless a separate approved functional task is opened.


## Independent AI Operating System product direction (2026-12-26)

- The long-term product direction is an **Independent AI Operating System**, combining an AI Freedom Platform with a universal AI work environment. Product promise: "Your AI. Your Infrastructure. Your Control."
- Preserve the local-first developer diagnostics CLI while evolving EnvFix beyond a generic chatbot or API-key aggregator.
- Provider independence is a core architectural constraint: conversations, memory, projects, skills, and workflows belong to EnvFix and must not be coupled to one model vendor. Provider-specific capability differences must be disclosed; do not promise identical behavior across models.
- Compute independence is a core architectural constraint: support optional local inference and managed cloud inference, abstracting multiple GPU/inference providers behind a provider-neutral compute interface. Users should not need to own a GPU. EnvFix must not silently incur unbounded compute spend.
- Managed cloud inference must have explicit budgets, per-user/workspace attribution, usage transparency, idle shutdown/scale-to-zero where supported, provider limits, and user-visible pricing. Cloud notebooks such as free Colab sessions are not treated as reliable production inference infrastructure.
- The **Continuity Engine** is foundational and model-independent. It combines structured memory, exact/keyword search, semantic retrieval, provenance, timestamps, confidence, versioning, conflict/supersession handling, and authorized context assembly. Memory spaces must be isolated (personal, work, project, team) and respect workspace/user permissions.
- Memory categories: episodic, semantic, procedural, project, and decision. Add task receipts and compact session-handoff records. Users can inspect, correct, export, scope, and delete memory. Missing context must be disclosed rather than fabricated.
- Skills are first-class, portable, self-contained packages inspired by https://github.com/IdentityCop/car-negotiation-skill. EnvFix must implement an internal skills ecosystem—import, inspect, version, review, enable, evaluate, invoke, share, discover, and rollback—not merely link to external skills. Imported instructions/scripts remain untrusted and inert unless a separately reviewed, bounded runtime permits execution. Existing immutable version pinning, capability review, scoped grants, WASM boundary, and marketplace foundations remain in force.
- Agent work must be durable and verifiable: Planner–Executor–Verifier, acceptance criteria, checkpoints, cancellation/recovery, explicit approvals, task receipts, audit history, and safe handoff between models/agents.
- Knowledge and research must be grounded: secure connectors, document/project knowledge, hybrid retrieval, citations, source verification, and clear distinction between evidence and model inference.
- Trust is a product feature: least-privilege permissions, isolated memory, sandboxing, approval gates, secret protection, auditability, backups, rollback, and transparent data handling.
- Portability must cover conversations, memory, projects, skills, prompts, and workflows through documented export/import formats and stable APIs/CLI/SDK.
- Additional product opportunities to validate: model quality laboratory (correctness, task success, cost per successful task, latency, reliability); AI task receipts; session handoff; budget forecasting; agent collaboration; safe connector integrations; optional privacy-preserving failure feedback.
- Responsible freedom means reducing unnecessary lock-in and enabling legitimate choice, including open-weight models, while respecting law, licenses, provider terms, and safeguards against genuine harm. Do not promise unrestricted AI or zero limitations.
- These are long-term product decisions and requirements, not claims of completed implementation. Track actual delivery status separately in PROJECT_STATE.md and docs/ROADMAP.md.
