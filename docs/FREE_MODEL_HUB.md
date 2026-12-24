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
- OpenRouter free routing is the only automatic free-only route in this milestone.
- Provider rate limits, model availability, and feature compatibility can change.


## Direct-chat free-only mode

The AI workspace can expose a free-only selector for direct cloud chat. The backend accepts `free_only=true` only for OpenRouter and only for the provider-managed `openrouter/free` router or a model currently verified as a `:free` variant in the live catalog. There is no paid fallback. For verified `:free` variants, EnvFix uses the live catalog's zero input/output prices rather than editable connection price fields. This guarantee does not yet extend to durable agent tasks, evaluations, or other execution paths; the UI must not imply otherwise.
