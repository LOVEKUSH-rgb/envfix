# React Models hub

The React Models route reuses the existing workspace-scoped provider, catalog, model gateway, usage, routing and local-agent APIs.

- Provider credentials are sent only on the create request over the authenticated API and encrypted server-side. The UI clears the password field after save and never reads a credential back.
- Connection testing performs a bounded model-list request only; it does not generate model tokens.
- The unified catalog preserves pricing/capability provenance. Unknown prices, account quota and unsupported capability values remain unknown, not zero or false.
- Local-agent pairing codes are single-use and expire after ten minutes. The code is displayed only after creation; paired credentials are never shown by the workspace API.
- Local inference requires an active paired device, a recent heartbeat, reachable Ollama, a reported model and explicit workspace-admin capability enablement. Revocation invalidates the device credential.
- Usage views display EnvFix-observed successful gateway usage. They do not claim provider quota remaining or complete provider billing.
- Backend membership, owner/admin, credential encryption, provider host allowlists, request limits and device authorization remain authoritative.
