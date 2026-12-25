# EnvFix React frontend foundation

This directory is the isolated React + TypeScript + Vite migration target.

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

## Migration boundary

This preview deliberately does not call the EnvFix API, handle authentication, or replace the current production frontend. The existing `envfix-web/index.html` remains authoritative and is not modified by this scaffold. This allows the React shell and route model to be built and checked without risking existing sign-in, provider, chat, skill, agent, project, or permission flows.

Feature pages will be migrated incrementally. Each migrated area must preserve the current API origin policy, authentication/session behavior, server-side workspace authorization, permission prompts, and existing product capabilities before the production entry point is switched.
