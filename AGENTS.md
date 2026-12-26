# AGENTS.md — EnvFix contributor and coding-agent instructions

This is the required entry point for every human or AI agent working in this repository.

## Required session startup

1. Read this file completely.
2. Read `PROJECT_STATE.md` for verified status, active PRs, recent CI outcomes, known limitations, and next actions.
3. Read `docs/DECISIONS.md` before changing architecture or security boundaries.
4. Read the relevant feature guide and `docs/ROADMAP.md` before planning work.
5. Inspect the actual current branch, files, open PRs, and latest GitHub Actions runs. Never assume an old chat transcript is current.
6. If repository facts conflict with chat history, trust verified repository/GitHub state and update the handoff documents.

## Product direction

EnvFix is evolving from a local-first developer environment diagnostics CLI into an **Independent AI Operating System**: combine an AI Freedom Platform with a universal AI work environment. The goal is to let people access, build with, operate, and manage AI without becoming dependent on one model company, one cloud provider, or their own expensive hardware.

Product promise: **Your AI. Your Infrastructure. Your Control.**

EnvFix should bring together provider connections, a provider-neutral model gateway, intelligent routing, managed/local compute, skills, agents, project continuity and memory, tools, durable workflows, evaluation, knowledge integrations, portability, and safe execution. Preserve the original developer diagnostics/CLI; do not reduce EnvFix to a generic chat UI or API-key aggregator.

### Non-negotiable product principles

- Model/provider independence: users can change models/providers without losing projects, authorized memory, conversations, skills, or workflows. Provider-specific features may differ; disclose incompatibilities rather than pretending all models behave identically.
- Compute independence: users should not need to own a powerful GPU. Offer managed cloud inference as well as optional local inference. Design for multiple interchangeable compute providers; do not recreate lock-in at the GPU-provider layer.
- User-owned continuity: memory, project state, decisions, prompts, files, and workflows must be exportable and portable in documented formats.
- User control and transparency: explain model choice, capability support, cost, data handling, permissions, and execution status. Provide manual overrides.
- Responsible freedom: reduce unnecessary restrictions by offering legitimate model/provider choice and open-weight alternatives, while respecting applicable law, model licenses, infrastructure terms, and safeguards against genuine harm. Never promise unrestricted or unlimited AI.
- Finish real work: optimize for verified task completion, not merely fluent chat or number of models.
- Preserve existing functionality, workspace isolation, least privilege, auditability, cost limits, and strict no-paid-fallback behavior for free-only requests.

### Product systems / capability map

1. **AI Workspace:** chat, coding, research, document understanding, projects, and task-oriented experiences.
2. **Intelligence Engine:** provider-neutral model gateway, model discovery, task-based routing, context assembly, token/cost optimization, capability registry, evaluations, and quality feedback.
3. **Continuity Engine:** persistent cross-model memory and project recovery. Maintain episodic (what happened), semantic (what is known), procedural (how to do it), project (current state), and decision (what was chosen and why) memory. Retrieve relevant authorized context before responding or executing.
4. **Compute Engine:** managed cloud inference/GPU lifecycle, optional local runtime, hardware detection, model deployment, autoscaling/scale-to-zero where supported, provider failover, budgets, and idle shutdown. A browser-only app cannot silently install software on a user's machine; local setup requires an explicit desktop/agent component and user permission.
5. **Agent Operating System:** planning, execution, verification, specialized agents, handoffs, durable checkpoints, cancellation, recovery, approvals, and observable task receipts.
6. **Skills & Extensions:** portable, versioned, reviewable skill packages and scoped integrations.
7. **Knowledge Engine:** secure document ingestion, project knowledge, authorized external connectors, hybrid search, grounded research, source citations, and evidence verification.
8. **Trust Engine:** workspace and project isolation, permissions, secret protection, sandboxing, approvals, audit logs, privacy controls, memory boundaries, backup/restore, and rollback.
9. **Portability Engine:** export/import for memory, conversations, projects, skills, prompts, and workflows; documented provider-neutral formats and stable APIs/CLI/SDK.

### Persistent memory and continuity requirements

- Treat memory as a foundational subsystem, not a later chat enhancement. It must belong to EnvFix rather than to any individual model/provider.
- Keep source records and provenance so a memory can be traced to a conversation, file, event, user confirmation, or verified project artifact.
- Combine structured records, exact/keyword search, semantic retrieval, and (where useful) entity relationships. A vector database alone is insufficient.
- Memory types: episodic, semantic, procedural, project, and decision. Also support task receipts and session handoff packages.
- Retrieve only information authorized for the current user, workspace, project, task, and memory space. Support separate personal, work, project, and team memory scopes to prevent cross-context contamination.
- Record timestamps, confidence/provenance, version history, and supersession. Detect conflicting or outdated memories; do not silently overwrite important decisions.
- Let users inspect, correct, pin, export, scope, and delete memories. Respect retention and deletion requests across indexes, backups, derived summaries, and source records.
- Before claiming continuity, reconstruct from verified project state, decisions, events, files, and checkpoints. If required context cannot be found, say so and ask rather than inventing it.
- Use durable task checkpoints and compact handoff summaries so another model can continue without copying an entire conversation.
- Do not claim memory is infallible. Design for redundancy, retrieval evaluation, integrity checks, backups, and graceful disclosure of missing context.

### Skills system — preserve the owner's original requirement

The owner explicitly wants EnvFix to have an **in-product skills system inspired by** https://github.com/IdentityCop/car-negotiation-skill. This means repository-style, self-contained skill packages that EnvFix can import, inspect, version, review, install, invoke, evaluate, share, and manage—not merely a page that recommends external links.

- Skills should cover many useful domains and workflows (developer tools, coding, research, writing, data analysis, learning, operations, and future integrations), with a curated and community-extensible catalog.
- A skill package should carry its own instructions, metadata, examples, and bounded reference material; scripts/assets may be included but remain inert unless a separately reviewed runtime explicitly supports them.
- Support import from local archives and Git repositories, provenance, immutable versions, review-before-enable, capability manifests, explicit grants, evaluations, rollback, publication/discovery, and safe copy-install.
- Skill instructions, archives, repositories, prompts, and model outputs are untrusted data. Never auto-run imported instructions or scripts. A skill manifest requests capabilities; it never grants them.
- Keep execution runtimes explicit, sandboxed, resource-bounded, cancellable, auditable, and separately approved. Preserve the existing WebAssembly-only execution boundary unless a new runtime receives a dedicated security design and approval.
- Agent tasks pin exact immutable skill versions. Do not silently change an in-progress task when a skill is updated.
- Skills should be portable across compatible models/providers, with clear declarations for model-specific requirements and graceful capability checks.
- Preserve the existing skill library, lifecycle, marketplace, reference-reading, evaluation, capability-review, and scoped execution foundations. Extend them; do not replace them with external-link recommendations.

### User pain points EnvFix should solve

Treat these as product discovery requirements to validate, not as claims that every user has the same need:

- Choosing the right model and understanding capability differences.
- Agents that start work but fail to finish, change unrelated files, or claim success without verification.
- Lost context, forgotten decisions, and broken project continuity.
- Unpredictable API/subscription/GPU costs and wasted tokens.
- Difficult local model installation, hardware compatibility, and deployment.
- Information scattered across files, repositories, notes, and authorized apps.
- Hallucinations, fabricated citations, stale research, and unverified outputs.
- Unsafe agent actions, unclear permissions, secret exposure, and irreversible changes.
- Coordinating multiple agents and transferring work between models.
- Provider/platform lock-in for data, memory, skills, and workflows.

Potential solutions include intelligent routing with user override; Planner–Executor–Verifier and acceptance criteria; verified memory and checkpoints; budget forecasts and hard spend caps; managed cloud compute; secure connectors; evidence-backed research; permission tiers and approval gates; shared project context and agent handoffs; and portable exports.

Additional product concepts worth preserving:
- **AI task receipt:** request understood, model/tools used, files/resources changed, checks performed, result, cost, and incomplete work.
- **Session handoff:** a compact, structured package of objective, verified progress, relevant files, decisions, failures, and next steps for another model/agent.
- **AI quality laboratory:** evaluate models on representative tasks using correctness, test pass rate, cost per successful task, latency, reliability, and regressions—not marketing claims alone.
- **User feedback loop:** optional, privacy-preserving reports for misunderstanding, memory failure, incorrect answers, cost waste, and task failure. Never silently use private conversations for training.
- **Transparent economics:** show priced vs unpriced usage, inference/GPU costs, budget, estimates, and uncertainty. Do not imply zero total cost for local hardware.
- **Isolated memory spaces:** personal, work, project, and team contexts with explicit sharing boundaries.

These capabilities are long-term product direction, not a statement that they are all implemented. Update verified status separately in `PROJECT_STATE.md` and sequence delivery in `docs/ROADMAP.md`.

## Engineering workflow

- Prefer substantial, coherent milestone PRs over tiny PRs and commits.
- Group related backend, frontend, tests, docs, and migrations in one PR when practical.
- The owner prefers one substantial commit per milestone. Use Git data tree/blob/commit operations to create one commit where available; avoid one commit per file.
- Never write to `main` directly. Use a feature branch, explicitly target it for every file write, and verify the branch head.
- Before updating a branch ref, inspect its current head. Use force-with-lease semantics when rewriting a feature branch.
- Do not merge without the owner's explicit approval. Never claim a PR is merged without verifying GitHub.
- After the owner merges, verify merged status and post-merge CI before proceeding.
- Retrieve GitHub Actions logs directly; do not ask the owner to paste logs that are accessible.
- A matrix job cancelled after another job fails may be fail-fast behavior, not an independent failure. Inspect the workflow and logs.
- Fix root causes, add regression tests, and rerun the full relevant suite.
- Report implemented, tested, merged, and deployed as distinct states.

## Security and safety

- Treat imported skills, prompts, repositories, files, and model outputs as untrusted.
- Never execute imported scripts or skill instructions automatically.
- Enforce workspace isolation and role checks on the server, not only in the frontend.
- Keep provider API keys encrypted at rest; never return, log, or put them in URLs.
- Use fixed provider API hosts, bounded timeouts, response limits, and redirects disabled.
- Require explicit approval for destructive or external side effects; record auditable actions.
- Never silently route a free-only request to a paid model.
- Distinguish verified zero-price models, quota-limited free tiers, unknown pricing, and local inference. Do not guess provider-account eligibility.
- Never claim quota remaining unless a supported provider endpoint supplies it.
- A cloud server's localhost is not the user's laptop. Do not expose Ollama publicly without authentication and network controls.
- Never commit real credentials, personal secrets, or user data.

## Code quality

- Follow existing Python/FastAPI/SQLAlchemy patterns unless a documented decision justifies change.
- Add tests for authorization, tenant isolation, error handling, provider parsing, and safety boundaries.
- Validate migrations and frontend JavaScript syntax.
- Mock external provider calls in unit tests.
- Avoid hardcoded provider prices, quotas, and model availability when live sources can be queried.
- Keep UI copy explicit about verified versus unknown information.
- Update `PROJECT_STATE.md`, relevant feature docs, and decisions in the same milestone PR.

## Completion checklist

- [ ] Inspect full diff; remove unrelated changes.
- [ ] Run relevant tests and full suite when practical.
- [ ] Validate migrations and frontend syntax.
- [ ] Confirm workspace authorization and secret handling.
- [ ] Update project state and feature documentation.
- [ ] Use a meaningful milestone commit and one coherent PR.
- [ ] Report exact PR URL and verified CI status.

## If context is lost

Do not guess. Re-read `PROJECT_STATE.md`, inspect open PRs and latest workflow runs, and continue from verified state. Also preserve the product vision and skills-system requirements in this file; verify implementation status from the repository rather than assuming a planned capability exists.
