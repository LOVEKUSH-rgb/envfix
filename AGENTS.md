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

EnvFix is evolving from a local-first developer environment diagnostics CLI into an integrated AI work platform. The platform should bring together provider connections, a model gateway, skills, agents, project memory, tools, durable workflows, evaluation, and safe execution. Preserve the original developer diagnostics/CLI; do not reduce EnvFix to a generic chat UI or API-key aggregator.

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

Do not guess. Re-read `PROJECT_STATE.md`, inspect open PRs and latest workflow runs, and continue from verified state. Persist new decisions and status in the repository.
