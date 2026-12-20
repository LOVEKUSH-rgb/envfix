# Security Policy

## Supported versions

Security fixes are developed against the latest code on the `main` branch. Older releases may not receive security updates.

## Reporting a vulnerability

Please use GitHub's private vulnerability reporting flow:
https://github.com/LOVEKUSH-rgb/envfix/security/advisories/new

Do not publish exploit details, credentials, access tokens, customer data, or other sensitive information in a public issue.

## Deployment security notes

- Use HTTPS for every deployed frontend and API endpoint.
- Set `ENVFIX_ENV=production` and a unique, high-entropy `ENVFIX_AUTH_SECRET` of at least 32 bytes.
- Use managed PostgreSQL, managed secret storage, restricted CORS origins, backups, and database migrations.
- Do not enable community fix ingestion until abuse prevention and independent verification are in place.
- Do not put backend secrets or team API keys in browser code.
- Review every proposed shell command before execution. EnvFix is not a substitute for reviewing commands and backups.
- The current SaaS foundation is not a security certification and does not yet include every production control (including email verification, password reset, distributed rate limiting, and hardened cookie sessions).
