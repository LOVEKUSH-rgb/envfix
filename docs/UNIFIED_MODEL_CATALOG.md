# Unified model catalog

The workspace catalog is available at `GET /api/workspaces/{workspace_id}/models/catalog`.

It combines:
- OpenRouter's current `:free` variants (live zero prompt/completion prices required).
- Gemini and Groq models discovered through enabled, encrypted workspace connections.
- The configured default model for enabled OpenAI and Anthropic connections (the current milestone does not claim a complete public provider catalog for these providers).
- Models reported by active paired Ollama devices, with current online/reachability and admin capability state.

## Metadata contract

Each item includes provider, connection identity, model ID/name, availability, pricing status, free-tier trust label, automatic-free-routing eligibility, capability fields, and provenance.

Capability fields are deliberately nullable. A null value means EnvFix has not verified the capability; it does not mean unsupported. Context length is populated only when supplied by a provider catalog.

Pricing statuses:
- `verified_zero_price`: current OpenRouter catalog reports exactly zero prompt and completion price for a model ID ending in `:free`.
- `configured`: both token rates are workspace-configured metadata, not independently verified by EnvFix.
- `unknown`: no trustworthy price is available.
- `local_hardware_not_metered`: Ollama hardware/electricity costs are not measured.

Gemini account/project free quota and Groq account/model pricing remain unverified. Neither is eligible for automatic free-only routing. Local Ollama models are not treated as zero-cost or as eligible for cloud free-only routing.

The endpoint requires workspace membership. Provider credentials remain server-side and are never returned. Provider failures are reported as per-connection warnings so one unavailable catalog does not hide other available models.
