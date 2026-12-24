# Free Model Hub

## Trust labels

- **OpenRouter `:free` variant:** returned only when the live catalog reports exactly zero prompt and completion prices and the model ID ends in `:free`. Free variants are rate-limited.
- **OpenRouter `openrouter/free`:** provider-managed free model router. It selects from currently available free models. Do not include paid fallback candidates.
- **Gemini:** authenticated model discovery lists models supported by the saved key. The model list does not prove account/project free-tier eligibility or remaining quota.
- **Groq:** authenticated model discovery lists models supported by the saved key. The model list does not prove per-model price or remaining quota.
- **Ollama:** local inference has no hosted token charge but uses the user's hardware and requires a secure local connector for cloud workspace access.

## Safety rules

- Never infer free access from a model's presence in a catalog.
- Never route Gemini or Groq through automatic free-only routing until account-specific eligibility or zero-cost usage can be verified.
- Never add paid fallback candidates to OpenRouter's free router.
- Keep API keys encrypted and server-side.
- Catalog calls require workspace membership; Gemini/Groq discovery requires owner/admin rights.
- Provider catalog content is untrusted; validate fields and bound network calls.
- Do not display provider quota remaining unless a supported quota endpoint supplies it.

## Endpoints

- `GET /api/workspaces/{workspace_id}/models/catalog/openrouter/free`
- `GET /api/workspaces/{workspace_id}/models/catalog/gemini?connection_id=...`
- `GET /api/workspaces/{workspace_id}/models/catalog/groq?connection_id=...`
- `POST /api/workspaces/{workspace_id}/models/generate`

## Current limitations

- Gemini/Groq discovery is informational, not proof of free-tier eligibility.
- Cloud model gateway does not yet provide secure remote Ollama connectivity.
- OpenRouter is the only provider currently eligible for strict free-only direct chat and durable agent tasks; automatic agent routing is deliberately disabled in free-only mode.
- Provider rate limits, model availability, and feature compatibility can change.


## Direct-chat free-only mode

The AI workspace can expose a free-only selector for direct cloud chat. The backend accepts `free_only=true` only for OpenRouter and only for the provider-managed `openrouter/free` router or a model currently verified as a `:free` variant in the live catalog. There is no paid fallback. For verified `:free` variants, EnvFix uses the live catalog's zero input/output prices rather than editable connection price fields. The guarantee now also extends to durable agent tasks through a persisted task policy and live revalidation before every model call. Evaluations and other model execution paths are not covered unless they explicitly expose and enforce their own free-only policy.


## Free-only durable agent tasks

Durable agent tasks can opt into the same no-paid-fallback policy as direct chat. The task stores its free-only flag and selected model, requires an explicitly selected OpenRouter connection, and rejects automatic provider routing. At queue time, EnvFix accepts only openrouter/free or a currently live-catalog-verified :free variant. The worker rechecks the selected model immediately before execution; if the model is no longer verified as free, the task fails before making a model call. All specialist calls in bounded orchestration use that same verified model. For accepted free-only tasks, catalog-verified zero input/output prices override editable connection price metadata in usage accounting.

This is a token-price guarantee, not an availability or quota guarantee. Provider rate limits, outages, model withdrawal and account-level restrictions can still prevent completion. EnvFix never silently substitutes a paid model.
