# EnvFix SaaS backend

FastAPI service for EnvFix accounts, workspaces, and opt-in developer analytics.

## Local development (PowerShell)

```powershell
cd envfix-backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:ENVFIX_AUTH_SECRET = "replace-with-a-long-random-secret"
uvicorn main:app --reload
```

API docs: http://127.0.0.1:8000/docs. Serve the frontend with `cd envfix-web; python -m http.server 5173` and open http://127.0.0.1:5173. Add `?api=https://your-api.example.com` to configure a different API origin.

## Account endpoints
- `POST /auth/register`: create user, owner membership, workspace, and starter team.
- `POST /auth/login`: verify credentials and issue a signed bearer token.
- `GET /auth/me`: return current user and workspaces.
- `GET /auth/workspaces` and `POST /auth/workspaces`: list/create workspaces.
- `GET /billing/plans`: publish tier metadata only; no payment is processed.

Passwords use PBKDF2-HMAC-SHA256 with unique random salts. Access tokens are HMAC-signed and expire after 24 hours. Set `ENVFIX_ENV=production` and a stable, high-entropy `ENVFIX_AUTH_SECRET` (at least 32 bytes) in deployment. Production startup fails closed if the secret is missing or too short. The development fallback is ephemeral and invalidates sessions on process restart.

Set `DATABASE_URL` to PostgreSQL for persistent multi-instance deployments. SQLite remains the local default. Set `ENVFIX_CORS_ORIGINS` to a comma-separated allowlist of exact production frontend origins. Community fix submission and lookup are disabled unless `ENVFIX_COMMUNITY_FIXES_ENABLED=true`; do not enable until abuse controls and independent verification are deployed.

## Before production launch
This is an initial SaaS foundation, not a production security certification. Add database migrations, managed secret storage, HTTPS, email verification, password reset, login throttling backed by shared storage, hardened cookie sessions, audit logging, automated backups, payment-provider integration and verified webhooks. Review CLI fix execution paths before unattended remediation. Never put API secrets in browser code.
