# Run EnvFix locally on Windows

This supported first-run path starts the web app, API, durable agent worker, PostgreSQL and Redis together. It is intended for development and personal evaluation, not production deployment.

## Requirements

- Windows 10/11 with PowerShell 5.1 or PowerShell 7.
- Python 3.10 or newer on PATH (the Python launcher py -3 is preferred).
- Docker Desktop with Docker Compose v2, running before startup.
- Git, if cloning the repository.

The first launch builds the backend image and can take several minutes. Docker Desktop must have enough memory for PostgreSQL, Redis, the API and worker.

## First launch

From the repository root in PowerShell:

~~~powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\start-local.ps1
~~~

The script creates envfix-backend/.env if it does not exist, generates unique local authentication, credential-encryption and PostgreSQL secrets, starts the API/worker/database/cache, serves the static web app on loopback, waits for the API health check, runs the local stack verification checks, and opens the browser. The checks confirm the required containers, that the durable worker has emitted its own startup marker (not merely that its container is running), PostgreSQL, Redis, API-to-PostgreSQL/Redis connectivity, API schema, and EnvFix web page are responding. This verifies worker initialization, not a live model-provider task; that final end-to-end journey still requires a real workspace and provider connection.

Generated secrets stay in the ignored .env file. Do not commit, upload or share it. The credential encryption key must remain stable: losing it makes provider keys already saved in this local database unreadable. Back it up securely if you need to preserve access to saved provider connections.

## Run verification again

Rerun the read-only checks at any time without restarting services:

~~~powershell
.\scripts\verify-local.ps1
~~~

The verifier does not create accounts, call model providers, change data, or delete volumes. It prints each check and exits nonzero if something is unhealthy.

## Local addresses

| Service | Address |
|---|---|
| EnvFix web app | http://127.0.0.1:5173 |
| FastAPI | http://127.0.0.1:8000 (loopback only) |
| Interactive API docs | http://127.0.0.1:8000/docs (loopback only) |
| API liveness | http://127.0.0.1:8000/health |
| API readiness | http://127.0.0.1:8000/ready |

Register an account in the web app to create your first workspace. Add provider API keys from workspace provider settings. For free-only use, select the explicit free-only option; free models can still be rate-limited or unavailable. EnvFix's free-only policy does not silently fall back to paid models.

## Stop and restart

Stop services while preserving the PostgreSQL data volume:

~~~powershell
.\scripts\stop-local.ps1
~~~

Start again with .\scripts\start-local.ps1. The generated .env and database volume are reused.

To intentionally delete the local database and all local workspace data:

~~~powershell
.\scripts\stop-local.ps1 -RemoveData
~~~

This is destructive. It removes the Compose database volume but does not remove the .env file.

## Troubleshooting

- Docker engine unavailable: open Docker Desktop, wait until its engine is running, then retry.
- Port 8000 occupied: stop the process using that port or change the loopback API port mapping in envfix-backend/docker-compose.yml and update the local API base in the frontend configuration if needed.
- Port 5173 occupied: the launcher reuses an existing listener. If it is not serving this EnvFix checkout, stop that process and rerun the launcher.
- API health check timeout: from envfix-backend, run docker compose logs --tail 100 api worker db cache.
- Provider credentials stop decrypting: restore the exact Fernet key from the original .env; do not generate a replacement while expecting old credentials to work.
- Clean database: use stop-local.ps1 -RemoveData only after deciding local data can be discarded.

## Security boundaries

- The launcher binds the static frontend to 127.0.0.1; it is not exposed to the LAN.
- Docker Compose binds the API and PostgreSQL host ports to `127.0.0.1`; they are not exposed to the LAN. Redis is not published to the host. The API reaches Redis through the Compose hostname `cache`; the local `.env` must not override this with `localhost`.
- The local Compose stack uses development settings and local-only secrets. Do not expose its ports publicly or treat it as production hardened.
- Agent tasks use the bounded worker/child-process architecture. This is not a guarantee that arbitrary hostile code is safe to execute; imported skill scripts remain inert unless a separately approved supported runtime is used.
- Stopping the stack preserves the database by default. Only the explicit -RemoveData option removes the database volume.

## Frontend API origin

The web app reads its API origin from the static `<meta name="envfix-api-base" content="">` setting in `envfix-web/index.html`. Leave it empty for the same-origin deployment default, or set it to the HTTPS origin of a separately hosted API (for example, `https://api.example.com`). Localhost automatically uses `http://127.0.0.1:8000`. The API origin is deliberately not accepted from a URL query parameter, so sign-in credentials and session tokens cannot be redirected to an arbitrary host by a crafted link.
