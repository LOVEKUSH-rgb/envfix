# EnvFix SaaS backend

FastAPI service for EnvFix accounts, workspaces, and opt-in developer analytics.

## Local development (PowerShell)

```powershell
cd envfix-backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:ENVFIX_AUTH_SECRET = "replace-with-a-long-random-secret"
alembic upgrade head
uvicorn main:app --reload
```

API docs: http://127.0.0.1:8000/docs. Serve the frontend with `cd envfix-web; python -m http.server 5173` and open http://127.0.0.1:5173. Add `?api=https://your-api.example.com` to configure a different API origin.


## Run the API and PostgreSQL with Docker Compose

From this directory:

```powershell
$env:POSTGRES_PASSWORD = "choose-a-local-database-password"
$env:ENVFIX_AUTH_SECRET = "replace-with-at-least-32-random-bytes"
docker compose up --build
```

The API is available at http://localhost:8000, its health probe is http://localhost:8000/health, and interactive API documentation is at http://localhost:8000/docs. Compose starts a separately supervised worker; each agent task runs in a spawned, killable child process with a wall-clock timeout. Linux applies per-child CPU/address-space limits, while Compose applies worker-container CPU, memory, PID and privilege limits. Native Windows supports spawned-process isolation and timeout termination, but POSIX per-child CPU/memory rlimits are unavailable; use Docker Compose for OS-level quotas. This is process isolation inside the worker container, not a separate container per task or a complete hostile-code sandbox. For a real deployment, use managed PostgreSQL, a managed secret store, HTTPS termination, a restrictive CORS allowlist, backups, migrations, and a non-development environment. Tune ENVFIX_AGENT_TASK_TIMEOUT_SECONDS, ENVFIX_AGENT_CHILD_CPU_SECONDS, ENVFIX_AGENT_CHILD_MEMORY_MB and ENVFIX_WORKER_CONTAINER_* for host capacity.

## Connect the CLI
Create a team in the web dashboard, copy its one-time API key, then run `envfix connect --url https://your-api.example.com`. The CLI validates the key against `GET /teams/me`, stores it in the local user config with restrictive permissions where supported, and can show the linked workspace with `envfix account`. Team API keys are stored as SHA-256 hashes by the backend; raw keys are returned only at creation/rotation. Use `envfix disconnect` to remove the saved key. Team telemetry remains disabled when local-only mode is enabled.

## Account endpoints
- `POST /auth/register`: create user, owner membership, workspace, and starter team.
- `GET /auth/verify-email`: consume a single-use email verification link.
- `POST /auth/verification/resend`: request another verification email.
- `POST /auth/password/forgot` and `POST /auth/password/reset`: request and consume a single-use, one-hour password reset link.
- `POST /auth/login`: verify credentials and issue a signed bearer token.
- `POST /auth/logout`: revoke all active sessions for the current account.
- `GET /auth/me`: return current user and workspaces.
- `GET /auth/workspaces` and `POST /auth/workspaces`: list/create workspaces.
- `GET /auth/workspaces/{id}/members`: list workspace members.
- `DELETE /auth/workspaces/{id}/members/{user_id}`: remove a non-owner workspace member (owner/admin only).
- `POST /auth/workspaces/{id}/invitations`: create a seven-day, email-bound invitation link (owner/admin only).
- `POST /auth/invitations/accept`: accept an invitation while signed in with the invited email address.
- `POST /auth/workspaces/{id}/teams/{team_id}/rotate-key`: rotate a team CLI API key (owner/admin only); the new key is shown once.

Invitation links are emailed automatically when SMTP is configured; if email delivery is unavailable, the workspace admin receives a manual copy link. Free and Pro workspaces are limited to one member, Team to ten, and Business to fifty.
- `GET /billing/plans`: publish tier metadata.
- `POST /billing/checkout`: create a hosted Stripe subscription checkout for a workspace owner/admin.
- `POST /billing/portal?workspace_id=...`: open Stripe customer portal for subscription management.
- `GET /billing/workspace/{workspace_id}`: show subscription status to workspace owners/admins.
- `POST /billing/webhook`: verify Stripe signatures and synchronize subscription state.

## Workspace memory

Workspace memory is explicit, inspectable, and user-controlled. It is separate from provider prompts and is not silently inferred from conversations.

- `POST /api/workspaces/{workspace_id}/memory`: create an entry with title, content, category, tags, provenance, confidence, and optional pin.
- `GET /api/workspaces/{workspace_id}/memory`: list entries with text search, category filter, pagination, and optional archived entries.
- `GET /api/workspaces/{workspace_id}/memory/{memory_id}`: inspect one entry.
- `PATCH /api/workspaces/{workspace_id}/memory/{memory_id}`: update entry fields.
- `POST .../{memory_id}/archive` and `POST .../{memory_id}/restore`: reversible lifecycle controls.
- `DELETE .../{memory_id}`: permanently delete an entry.

Every operation is workspace-scoped. Members can create entries and modify/archive/delete entries they authored; workspace owners and admins can manage all entries. Categories are constrained to general, project, decision, preference, constraint, fact, and reference. Entries retain source type/reference, author and updater IDs, timestamps, confidence, tags, and pin state. Archived entries are excluded from ordinary listing and can be restored. This foundation deliberately does not auto-inject memory into agent prompts; retrieval/injection policies and explicit per-task selection are a later milestone.

## Durable task API (initial execution foundation)

Signed-in users can create and inspect durable tasks inside workspaces where they are members:

- `POST /api/workspaces/{workspace_id}/tasks`: create a queued task. Supports an optional `Idempotency-Key` header.
- `GET /api/workspaces/{workspace_id}/tasks`: list tasks (`limit` and `offset` supported).
- `GET /api/workspaces/{workspace_id}/tasks/{task_id}`: inspect a task and its event history.
- `POST /api/workspaces/{workspace_id}/tasks/{task_id}/cancel`: cancel a queued task or request cancellation of a running task.

Example task body:

```json
{
  "title": "Prepare competitor research",
  "goal": "Prepare a sourced comparison of competitors in the AI agent market.",
  "context": {"project": "market-research"},
  "budget_limit_usd": 2.5,
  "max_steps": 20
}
```

This milestone is a durable task registry, **not yet an autonomous agent runner**. Tasks remain queued until a worker runtime is introduced. It does not call model providers, execute skills, or access external tools. The task and its creation/cancellation events are persisted in the database. Apply schema changes with `alembic upgrade head`.

## Direct model gateway and usage history

The workspace model gateway uses the encrypted provider connections:

- `POST /api/workspaces/{workspace_id}/models/generate`: send one prompt to an enabled connection.
- `GET /api/workspaces/{workspace_id}/models/usage`: inspect recent prompt/completion token usage and optional cost estimates.

The gateway currently supports OpenAI Chat Completions, Anthropic Messages, Google Gemini generateContent and Groq's OpenAI-compatible endpoint. A request can choose the saved connection's default model or override it, and can bound output with `max_output_tokens` (1-8192). Provider-reported token usage is persisted per request.

Optional input/output prices can be saved on a provider connection in USD per million tokens. These prices are supplied by the workspace administrator and must be kept current. When prices are configured, the gateway calculates an estimated cost from provider-reported token usage. The optional `preflight_cost_limit_usd` rejects requests whose conservative byte-based preflight estimate exceeds the limit; it is **not a guaranteed billing cap**. Provider tokenization, pricing changes, taxes and provider-side charges can differ. Without configured prices, token counts are still recorded but cost remains unavailable.

The initial gateway is a direct single-model request API. Cost-aware automatic routing is available for durable tasks when workspace admins opt in. Provider fallback, streaming, multi-step agent runs, skill execution and hard provider-side spending quotas are not implemented yet.

## Workspace model-provider credential vault

Workspace owners and admins can register their own cloud-provider API keys. Supported providers in this initial vault are OpenAI, Anthropic, Google Gemini and Groq.

- `GET /api/workspaces/{workspace_id}/providers`: list safe connection metadata only.
- `POST /api/workspaces/{workspace_id}/providers`: save an encrypted provider key, label and default model.
- `POST /api/workspaces/{workspace_id}/providers/{connection_id}/enable`: enable a connection.
- `POST /api/workspaces/{workspace_id}/providers/{connection_id}/disable`: disable a connection.
- `DELETE /api/workspaces/{workspace_id}/providers/{connection_id}`: delete a connection.

Before accepting keys, configure a stable Fernet encryption key in the backend deployment environment. Generate one locally:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Set the generated value as `ENVFIX_CREDENTIAL_ENCRYPTION_KEY` in your hosting provider's secret manager. Never commit it to Git, send it in chat, or put it in frontend code. Back it up securely: changing or losing this key makes existing encrypted provider credentials unreadable. The API returns only a masked key hint and never returns the raw or encrypted key.

Provider credentials are stored encrypted and used by the model gateway. Cost-aware automatic routing is available for durable tasks. Provider fallback, capability/quality-aware routing and hard provider-side spending quotas remain follow-up work.

## Built-in skill catalog

EnvFix ships a small provider-neutral starter catalog across research, software development, education, business, writing, data analysis, travel and consumer negotiation.

- `GET /api/skills/catalog`: list built-in skills.
- `GET /api/skills/catalog/{slug}`: inspect a built-in skill package.
- `GET /api/skills/catalog?q=python`: search by name, description or tags.
- `GET /api/skills/catalog?category=Education%20%26%20Learning`: filter by category.
- `POST /api/workspaces/{workspace_id}/skills/install/{slug}`: copy a built-in skill into a workspace.

Built-in and imported skills are stored as workspace packages and remain disabled until explicitly acknowledged. These starter skills are instruction packages only; they do not carry model credentials, tool permissions or autonomous execution rights.

## Workspace skill library (initial package-ingestion milestone)

All endpoints require a signed-in user who belongs to the target workspace.

- `POST /api/workspaces/{workspace_id}/skills/import`: multipart upload of a ZIP or `.skill` archive.
- `POST /api/workspaces/{workspace_id}/skills/import/github`: import one skill from a public GitHub repository using `repository`, optional `ref` and optional `skill_path`.
- `GET /api/workspaces/{workspace_id}/skills`: list/search workspace skills; supports `q`, `enabled`, `limit` and `offset`.
- `GET /api/workspaces/{workspace_id}/skills/{skill_id}`: inspect manifest and package files.
- `POST /api/workspaces/{workspace_id}/skills/{skill_id}/enable`: requires `{"acknowledge_untrusted": true}`.
- `POST /api/workspaces/{workspace_id}/skills/{skill_id}/disable`: disable a workspace skill.
- `DELETE /api/workspaces/{workspace_id}/skills/{skill_id}`: remove a workspace skill.

GitHub import example:

```json
{
  "repository": "IdentityCop/car-negotiation-skill",
  "ref": "main",
  "skill_path": ""
}
```

If a repository contains multiple skills, set `skill_path` to the selected skill directory, such as `skills/car-negotiation`. Only public GitHub repositories are supported by this initial importer.

**Safety boundary:** package files are stored as inert UTF-8 text. The importer does not run scripts, install dependencies, or grant tools. It rejects unsafe archive paths, symlinks, encrypted entries, oversized/compression-bomb files, common credential files and detected hard-coded keys. Text is scanned for risky instruction patterns. Imported packages start disabled; enabling requires explicit acknowledgement that their content is untrusted. Packages with detected high-risk indicators cannot be enabled or executed until the content is revised and re-imported. The current one-step task executor can include the selected skill's `SKILL.md` as untrusted guidance. It does not execute package scripts or grant tools.

## Durable AI task execution

Tasks can now be associated with a workspace provider connection and an optional enabled skill package when created:

```json
{
  "title": "Prepare a competitor research brief",
  "goal": "Compare three competitors and explain the evidence and limitations.",
  "provider_connection_id": "WORKSPACE_PROVIDER_CONNECTION_UUID",
  "skill_package_id": "OPTIONAL_ENABLED_SKILL_UUID",
  "context": {"market": "developer tools"},
  "budget_limit_usd": 0.25,
  "max_steps": 1
}
```

The task API validates that selected provider connections and skills belong to the same workspace and are enabled. Only workspace owners/admins can queue paid model tasks or call the direct model-generation endpoint; ordinary members can inspect workspace usage and task history. Paid model tasks are configured for one attempt to avoid automatic duplicate provider charges after ambiguous worker failures.

Run the worker as a separate process from the backend directory:

```bash
cd envfix-backend
python -m execution_worker
```

The worker must use the same `DATABASE_URL` and `ENVFIX_CREDENTIAL_ENCRYPTION_KEY` as the API service. Optional settings are `ENVFIX_WORKER_ID`, `ENVFIX_WORKER_POLL_SECONDS` and `ENVFIX_WORKER_LEASE_SECONDS`.

The current executor performs one model call per task and can include one explicitly selected enabled skill's `SKILL.md` guidance. It has no browser, shell, filesystem, MCP or external application tools. It does not autonomously perform multi-step actions. Tasks without a provider connection remain queued for later configuration. Durable tasks can opt into deterministic cost-aware provider selection using workspace-configured prices. A task budget is checked using the configured token prices and a conservative preflight estimate; this is not a guaranteed provider billing cap.

### Worker runtime primitives

The backend also includes `execution_runtime.py`, which provides trusted worker code with:

- Atomic task claiming (PostgreSQL `FOR UPDATE SKIP LOCKED` plus conditional-update guard).
- Worker-owned leases and heartbeats.
- Bounded retry attempts and delayed retry scheduling.
- Recovery of expired leases after a worker process disappears.
- Worker ownership checks before completing or failing a task.
- Bounded result payloads and basic credential redaction in error summaries.

These are runtime primitives, not a deployed worker service. An application must supply a trusted executor to `run_task_once()`. No model or skill code is loaded automatically. A supervisor, periodic heartbeat loop, provider gateway, permission checks and end-to-end execution tests remain follow-up work.

## Stripe setup (optional)
Create recurring products/prices in Stripe, then configure `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_ID_PRO`, `STRIPE_PRICE_ID_TEAM`, `STRIPE_PRICE_ID_BUSINESS`, and `ENVFIX_WEB_URL`. Configure a Stripe webhook endpoint at `/billing/webhook` for `checkout.session.completed`, `customer.subscription.updated`, and `customer.subscription.deleted`. Checkout stays disabled until the secret key and webhook signing secret are present; each paid plan also needs its Price ID. Never expose Stripe secrets in the browser.

Passwords use PBKDF2-HMAC-SHA256 with unique random salts. Access tokens are HMAC-signed and expire after 24 hours. Set `ENVFIX_REQUIRE_EMAIL_VERIFICATION=true` to require email verification before login or API use; configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, and `SMTP_USE_SSL`. Password reset uses the same SMTP configuration. Set `ENVFIX_API_URL` and `ENVFIX_WEB_URL` so email and invite links point to the deployed services. Set `ENVFIX_ENV=production` and a stable, high-entropy `ENVFIX_AUTH_SECRET` (at least 32 bytes) in deployment. Production startup fails closed if the secret is missing or too short. The development fallback is ephemeral and invalidates sessions on process restart.

Set `DATABASE_URL` to PostgreSQL for persistent multi-instance deployments. Configure `REDIS_URL` for shared login rate limiting; production mode refuses login when the shared limiter is not configured. The Compose stack includes Redis for local testing. SQLite remains the local default. Set `ENVFIX_CORS_ORIGINS` to a comma-separated allowlist of exact production frontend origins. Community fix submission and lookup are disabled unless `ENVFIX_COMMUNITY_FIXES_ENABLED=true`; do not enable until abuse controls and independent verification are deployed.

## Before production launch
This is an initial SaaS foundation, not a production security certification. Add database migrations, managed secret storage, HTTPS, email verification, password reset, login throttling backed by shared storage, hardened cookie sessions, audit logging, automated backups, payment-provider integration and verified webhooks. Review CLI fix execution paths before unattended remediation. Never put API secrets in browser code.


## Run API and worker together with Docker Compose

The Compose stack now includes a separate durable task worker. From this directory, create a local `.env` file based on `.env.example` and set at least:

- `POSTGRES_PASSWORD`: a strong local database password.
- `ENVFIX_AUTH_SECRET`: a stable random value of at least 32 bytes.
- `ENVFIX_CREDENTIAL_ENCRYPTION_KEY`: a Fernet key generated with the command below.

Generate the encryption key locally (do not paste it into chat or commit it):

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Then start the complete stack:

```powershell
docker compose up --build -d
docker compose ps
docker compose logs -f api worker
```

The API container applies Alembic migrations before starting. The worker starts after the API health check succeeds and shares the same PostgreSQL database and credential encryption key. The worker is a separate process; scaling the API does not implicitly create extra worker loops. You can scale workers with `docker compose up -d --scale worker=2` when additional throughput is needed.

For local development without Docker, run the API and worker in separate terminals from `envfix-backend`, with the same `DATABASE_URL` and `ENVFIX_CREDENTIAL_ENCRYPTION_KEY` exported in both environments:

```powershell
python -m execution_worker
```

The worker currently performs one provider model call per task. It has no browser, shell, filesystem, MCP or external application tools, and it does not yet implement multi-step agent planning, quality-aware provider routing or hard provider-side spend caps. Keep provider keys and the Fernet key in a secret manager for production.


## Workspace tool gateway: permissions and approvals

The first tool-gateway milestone adds a workspace-scoped registry and authorization control plane. It does **not** execute tools yet; every registry entry currently reports `execution_available: false`. A later isolated runner must re-check grants and approval state immediately before any side effect.

- `GET /api/workspaces/{workspace_id}/tools/catalog`: list registered tools and whether the signed-in user has a grant.
- `POST /api/workspaces/{workspace_id}/tools/invoke`: execute a registered read-only capability after checking the signed-in user's enabled grant. The first executable tools are `workspace.tasks.list`, `workspace.tasks.read` and `workspace.skills.list`. Arguments are schema-bounded, results are workspace-scoped, and each invocation is written to the audit log.
- `GET /api/workspaces/{workspace_id}/tools/grants`: list workspace grants (owner/admin only).
- `POST /api/workspaces/{workspace_id}/tools/grants`: create or update a user's grant (owner/admin only). Body: `{"user_id": 12, "tool_name": "workspace.files.write", "enabled": true}`.
- `POST /api/workspaces/{workspace_id}/tools/approvals`: request approval for a registered side-effecting tool. Requires an enabled grant; approval expires after 24 hours.
- `GET /api/workspaces/{workspace_id}/tools/approvals`: list approval requests; members see only their own, workspace admins see all.
- `POST /api/workspaces/{workspace_id}/tools/approvals/{approval_id}/approve` and `/deny`: admin review. The requester cannot approve their own request.
- `GET /api/workspaces/{workspace_id}/tools/audit`: inspect permission and approval events (owner/admin only).

The registry starts with executable read-only workspace task/skill capabilities and gated file-write/browser-navigation capabilities. The read-only invocation endpoint requires a per-user workspace grant. File writes and browser navigation remain unavailable: an approval record alone never executes them. Grants are workspace- and user-scoped. Approval arguments are bounded to 16 KB and reject common credential-bearing field names; secrets must never be passed as tool arguments. Audit entries record decisions and metadata, not provider credentials.

Apply the schema with `alembic upgrade head`. This control plane is intentionally separate from execution: an approved request is **not** a command to run, and no browser, filesystem, shell, or external API tool is invoked by these endpoints.


## Empirical model evaluation

Workspace owners/admins can compare up to three enabled provider connections against the same user-authored benchmark suite:

- `POST /api/workspaces/{workspace_id}/model-evaluations`: run 1-5 test cases against 1-3 selected connections.
- `GET /api/workspaces/{workspace_id}/model-evaluations`: list recent runs.
- `GET /api/workspaces/{workspace_id}/model-evaluations/{run_id}`: inspect one run and its outputs.

Example request:

```json
{
  "connection_ids": ["CONNECTION_UUID_A", "CONNECTION_UUID_B"],
  "cases": [
    {
      "id": "structured-answer",
      "prompt": "Return JSON with an answer field containing the number 42.",
      "expected_contains": ["42"],
      "require_json": true
    },
    {
      "id": "explanation",
      "prompt": "Explain why caching can reduce repeated API latency.",
      "expected_contains": ["repeated"]
    }
  ],
  "max_cost_usd": 0.05,
  "max_output_tokens": 512
}
```

The endpoint requires configured input/output prices for every selected connection and performs a conservative preflight estimate before making provider calls. It also checks the remaining estimate between calls and records benchmark usage in the normal model-usage ledger. Limits are 3 connections, 5 cases, 40 KB of combined prompts, 1,024 output tokens per case and a maximum explicit budget of USD 1. The budget is a protective estimate, **not a guaranteed provider billing cap**: provider tokenization, reported usage and price changes can differ. Runs and generated outputs are persisted in the workspace; treat benchmark prompts and outputs as workspace data.

Scores are intentionally empirical and transparent: a case can check required text fragments and/or valid JSON. If no deterministic checks are supplied, the score is null. The API does not use a second model as an LLM judge, infer vendor-wide rankings, or claim semantic quality from simple checks. Every successful result is marked for manual review. Use the same representative cases across connections and inspect the outputs before choosing a model. Apply the schema with `alembic upgrade head`.


## Evidence-based automatic model routing

Durable tasks can opt into automatic routing with a workspace-selected strategy:

- `cost_optimized` (default): selects the lowest conservative estimate among enabled connections with complete configured input/output prices.
- `quality_first`: selects the highest average score from the workspace's own completed/partial empirical evaluations, then uses estimated cost as a tie-break.
- `balanced`: combines the measured score with relative cost efficiency using the deterministic utility `sqrt(quality_score × cheapest_qualified_cost / candidate_cost)`.

Example task request:

```json
{
  "title": "Prepare a concise research brief",
  "goal": "Compare the available options and explain the evidence.",
  "auto_route": true,
  "routing_strategy": "balanced",
  "budget_limit_usd": 0.25,
  "max_steps": 1
}
```

The workspace profile endpoint is `GET /api/workspaces/{workspace_id}/models/routing-profiles`. It returns safe provider/model metadata, configured-pricing availability, average deterministic score, scored-result count, distinct test-case count and routing eligibility. Task creation events record the selected strategy, provider/model, cost estimate and quality evidence so a route can be audited later.

Quality-aware strategies require at least **3 successful scored evaluation results across at least 2 distinct test cases** for a candidate. They refuse to route if no enabled, priced connection meets that evidence threshold; they never silently fall back to cost-only routing. Candidates outside the task's configured budget are excluded before quality ranking. The default `cost_optimized` strategy does not require benchmark evidence.

Quality scores are averages of the workspace's own expected-text and JSON-validity checks. They are advisory signals, not semantic quality guarantees, universal model rankings or predictions for every task. Run representative test suites and manually review outputs before relying on the scores. Prices remain workspace-configured estimates, not provider-side spending caps. Automatically selected paid tasks are limited to one worker attempt to reduce duplicate-charge risk after ambiguous failures.


## Controlled workspace memory in agent tasks

Durable task creation can opt in to retrieval from the workspace's explicitly curated memory store:

```json
{
  "title": "Continue the API architecture work",
  "goal": "Review the current design and propose the next implementation step.",
  "provider_connection_id": "WORKSPACE_PROVIDER_CONNECTION_UUID",
  "memory_enabled": true,
  "memory_limit": 8,
  "memory_query": "API architecture decisions",
  "memory_categories": ["project", "decision", "constraint"]
}
```

Memory retrieval is **off by default**. When enabled, EnvFix searches only active entries in the same workspace, applies optional category filters, ranks by deterministic lexical overlap (title and tags weighted above body matches), and includes at most 20 entries and 12 KB of serialized reference context. Archived entries are excluded. Pinned entries receive a small ranking boost; they are not allowed to bypass workspace boundaries or the context cap. Each returned entry includes its ID, category, tags, source metadata, confidence, update timestamp, relevance score and matched terms.

The task result reports the selected memory entries and provenance. A `memory.retrieved` task event records selected IDs and context size without duplicating memory content. Retrieved content is always treated as untrusted reference data, never system instructions, permissions or executable code. No memory is captured automatically. The retrieval method is deterministic lexical matching; it does not require embeddings or a third-party vector database.

Task request fields: `memory_enabled` (boolean, default false), `memory_limit` (1-20, default 8), `memory_query` (optional additional query, max 500 characters), and `memory_categories` (optional unique list of supported memory categories).
