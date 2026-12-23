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
