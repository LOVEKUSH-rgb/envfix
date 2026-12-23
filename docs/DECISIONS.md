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

## Project memory

- The repository is the durable project memory.
- `AGENTS.md` defines how an agent starts and works.
- `PROJECT_STATE.md` records verified current status and next actions.
- `docs/ROADMAP.md` records planned milestones.
- This file records architectural decisions.
- Update these files in milestone PRs; do not rely on chat history alone.
