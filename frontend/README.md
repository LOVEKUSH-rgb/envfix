# EnvFix React frontend

This directory is the incremental React + TypeScript + Vite migration target.

## Development

Requires Node.js 22 or newer.

```bash
npm install
npm run dev
npm test
npm run typecheck
npm run build
```

The build output is written to `frontend/dist/`.

## Authentication and workspace bootstrap

The React entry point now implements the account and session boundary against the existing FastAPI API:

- API origin resolution matches the legacy deployment rule: an explicit `envfix-api-base` origin wins; loopback development defaults to `http://127.0.0.1:8000`; other deployments use the page origin. Remote API origins must use HTTPS and may not contain credentials, paths, queries, or fragments.
- Access tokens remain in tab-scoped `sessionStorage` under the existing `envfix_token` key. They are sent only in the Authorization header, never in URLs or persistent local storage.
- Registration, sign-in, email verification callback, forgot/reset password, session restoration, invitation acceptance, sign-out and workspace overview use the existing API contracts.
- A rejected authenticated request clears the local session. Sign-out clears the local token even if the server cannot be reached; the UI does not claim server revocation succeeded when it could not be confirmed.
- Workspace membership and overview data are fetched from the API. Server-side authorization remains authoritative.

## Migration boundary

The existing `envfix-web/index.html` remains the production entry point. The React frontend is not yet a replacement for all feature pages; do not switch production until feature parity, browser-level critical-flow tests, and rollback checks are complete. No iframe or unsafe HTML injection is used to bridge the old UI.
