# Workflow webhook triggers

Webhook subscriptions let an external service start an existing reusable workflow. Each accepted event becomes a normal durable AgentTask and AgentWorkflowRun; provider routing, skill selection, budgets, free-only policy, worker leases, checkpoints, cancellation and approvals remain enforced by the existing runtime.

## Security and limits

- Only workspace owners/admins can create, enable, disable, rotate or delete subscriptions. Workspace members can inspect subscription metadata and bounded delivery history.
- Creation and secret rotation return a cryptographically random bearer secret once. Only its SHA-256 digest is stored; list and history endpoints never return it.
- Send the secret in `Authorization: Bearer <secret>` over HTTPS. Also send `X-EnvFix-Timestamp` (Unix seconds), `X-EnvFix-Event-Id` (up to 80 safe characters), `X-EnvFix-Event-Type` and `X-EnvFix-Signature`.
- Timestamps outside a five-minute acceptance window are rejected. Event IDs are unique per subscription; replaying the same ID returns the original delivery and never enqueues a second task.
- Payloads must be JSON objects no larger than 24 KiB. Event type must be explicitly listed on the subscription. The payload is untrusted data passed as workflow context; it does not grant tools or permissions.
- Secrets are bearer credentials. Protect them like API keys, use HTTPS, and rotate immediately if exposed. The signature is `sha256=` followed by HMAC-SHA256 over `timestamp + "." + raw_request_body`. The HMAC key is the SHA-256 digest of the bearer secret; this lets EnvFix verify signatures without storing the raw secret. Use the exact raw request bytes when signing.
- Configure request rate limiting at the deployment ingress/reverse proxy. This API bounds body size and rejects stale/replayed events, but a distributed per-subscription rate limiter is not included in this version.
- Delivery history stores event ID/type, payload digest, processing status, run link and a bounded error summary. It does not expose raw credentials.

## Management API

- `POST /api/workspaces/{workspace_id}/workflows/{workflow_id}/webhooks` with `{"name":"GitHub pushes","event_types":["push","release.published"],"enabled":true}`.
- `GET /api/workspaces/{workspace_id}/workflows/{workflow_id}/webhooks`.
- `PATCH /api/workspaces/{workspace_id}/workflows/{workflow_id}/webhooks/{subscription_id}` with `{"enabled":false}`.
- `POST .../{subscription_id}/rotate-secret` returns a new one-time secret and invalidates the old one.
- `DELETE .../{subscription_id}`.
- `GET .../{subscription_id}/deliveries?limit=50` returns bounded delivery audit metadata.

## Delivery protocol

Send a JSON object to `POST /api/webhooks/{subscription_id}` with the five headers above. The unique (subscription, event ID) constraint and deterministic task idempotency key prevent duplicate submissions. Accepted events use the existing durable agent queue.

Visual graph nodes, provider-specific signature adapters, distributed ingress rate limiting and automated retry/dead-letter delivery are not included in this milestone.
