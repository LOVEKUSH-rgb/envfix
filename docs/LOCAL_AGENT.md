# Secure local EnvFix agent (initial release)

EnvFix's cloud API cannot connect to a developer computer's localhost. The local agent therefore makes outbound HTTPS requests to EnvFix. Do not expose Ollama's port 11434 to the public internet.

## What this release does

- Workspace admins create a one-time pairing code. It expires after 10 minutes and can be consumed once.
- The local agent exchanges that code for a high-entropy device credential. The server stores only its SHA-256 hash and shows the raw credential once.
- The device credential is workspace-scoped and can be revoked by a workspace owner/admin.
- The agent periodically checks only http://127.0.0.1:11434/api/tags and reports Ollama reachability and model names.
- The backend reports devices online when a heartbeat was seen within the last 90 seconds.
- The local agent sends no source files, prompts, environment variables, API keys, or command output.

This is a read-only inventory/health foundation. It does not yet proxy inference, execute remote commands, run skills, or accept arbitrary cloud instructions. Those require a separately reviewed, typed job protocol and explicit permissions.

## Pair a Windows computer

1. Sign in to EnvFix and create a pairing code for the target workspace using POST /local-agents/workspaces/{workspace_id}/pairing-codes with a user bearer token and JSON body {"label":"My Windows PC"}.
2. Clone the EnvFix repository on the target computer, open PowerShell in its root folder, and run python -m pip install .
3. Pair the device (use the API URL for your EnvFix deployment): envfix-agent pair --url https://YOUR-ENVFIX-API --code YOUR_ONE_TIME_CODE --name "My Windows PC".
4. Start the agent with envfix-agent run.

For a local development API, HTTP is permitted only for localhost. Remote deployments require HTTPS.

## Operations and safety

- The agent listens on no network port. It initiates outbound HTTPS only.
- The Ollama address is fixed to loopback; no user-supplied host or URL is accepted.
- Pairing codes expire and are single-use. Device credentials are never included in list responses.
- The local credential file is stored under the current user's application configuration directory and restricted to owner-only permissions where supported.
- Revoke a device with DELETE /local-agents/workspaces/{workspace_id}/{agent_id}. Revocation invalidates the credential immediately.
- Keep the local computer trusted and updated. This first release does not provide inference relay or remote execution.

## Using local Ollama for workspace inference

After pairing, run the local agent continuously:

```powershell
envfix-agent run
```

A workspace owner/admin can enable **Ollama inference** for the paired device in the Local AI panel. Workspace members can then select a model reported by that device, submit a prompt, and receive the result in the dashboard.

The relay is intentionally narrow:
- The local agent polls EnvFix over its authenticated outbound HTTPS connection.
- It calls only Ollama's fixed loopback endpoint at `127.0.0.1:11434/api/chat`; no remote URL or shell command is accepted.
- Requests are bounded to 16,000 prompt characters, 2,000 system-prompt characters, 4,096 output tokens, and a 10-minute queue lifetime.
- The agent returns generated text or a bounded error summary.
- Request status is workspace-scoped and audit events record metadata, not prompt text.
- Revoking the device invalidates its credential; disabling inference prevents new jobs from being claimed.

Prompts are sent from the cloud workspace to the paired computer and stored while queued. Do not submit secrets or sensitive content unless your workspace policy permits that data flow. The local agent does not execute tools, read workspace files, run skills, or expose Ollama to the internet.


## Unified model usage

Local model requests can be submitted through the workspace model gateway at `POST /api/workspaces/{workspace_id}/models/local-generate`. Poll `GET /api/workspaces/{workspace_id}/models/local-requests/{request_id}` for the result. Completed calls appear in the same model usage ledger as cloud providers under provider `ollama`.

Ollama's `prompt_eval_count` and `eval_count` are recorded when supplied by the local server. Hosted API cost remains unavailable/not applicable; EnvFix does not currently estimate electricity or hardware depreciation.
