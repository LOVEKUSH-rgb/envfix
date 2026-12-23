# EnvFix project state

Last verified update: 2026-12-23 (UTC)
Repository: https://github.com/LOVEKUSH-rgb/envfix
Default branch: `main`

## Product objective

Build EnvFix into a reliable AI work platform while preserving its local-first developer diagnostics CLI. The near-term user priority is one hub for discovering and using free API models without accidental paid usage.

## Active milestone: Secure Local EnvFix Agent / Ollama Connector

- PR #32 is merged; post-merge Tests workflow succeeded.
- This implementation is on `feat/secure-local-agent-ollama-connector`.
- Scope: one-time pairing, hashed device credentials, 30-day credential expiry, revocation, outbound heartbeat, and read-only Ollama model inventory.
- It intentionally does not yet proxy inference or execute cloud-supplied commands.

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

1. Complete PR #32 only after fixing CI and all required checks pass.
2. Secure local EnvFix agent/Ollama connector: pairing, short-lived credentials, outbound connection, capability allowlist, revocation, audit, and no public unauthenticated Ollama.
3. Unified provider model catalog: capabilities, modalities, context, health, free/paid/unknown trust labels, cache freshness, provenance.
4. Safe free-only routing across providers only where price/quota eligibility is verifiable; no paid fallback.
5. Connection testing and usage/limit dashboards; distinguish EnvFix-observed usage from provider-reported quota.
6. Durable workflow builder and resumable agent execution beyond single model-response checkpoints.
7. Skills system: versions, permissions, sandboxed execution, evaluations, sharing, marketplace.
8. Production hardening: rate limits, tenant isolation, secret rotation, observability, backup/restore, deployment docs, cost controls.

## Owner preferences

- Work in large coherent milestones, not tiny tasks.
- Prefer one substantial PR and one commit per milestone where practical.
- The owner handles unavoidable GitHub merge approval; do not assume approval.
- Take initiative and retrieve repository/CI data instead of asking for pasted logs.
- Explain technical concepts simply and directly.
- Never overstate implementation, test, merge, or deployment status.

## Resume procedure

1. Read `AGENTS.md`.
2. Check PR #32 status and current head SHA.
3. Inspect latest Actions runs for that exact head.
4. If open, retrieve failed logs and fix the root cause.
5. If merged, verify post-merge CI and advance to the next milestone.
