# Security and Secrets Audit

## Secret audit summary

No secret values are included in this report.

## Tracked secrets

No institutional or Super Admin environment file is tracked.

## Local environment files

The local institutional `.env` contains development/database, JWT, Flask and mail configuration. The local Super Admin `.env` contains platform database, Redis, Flask, JWT and MFA key configuration.

These files are ignored by Git and must be treated as sensitive.

Required actions:

- Rotate the Super Admin database, Redis, Flask, JWT and MFA values if they were used outside a disposable environment.
- Rotate the institutional database password if it was used outside a disposable environment.
- Replace all mail and SMTP placeholders before live email is enabled.
- Do not copy local `.env` files into Docker images or commit them.

## Tracked logs

`backend/logs/app.log` was tracked and has been removed. Runtime logging should remain outside Git through ignore rules.

## Docker/build secret risk

- The root Docker build context excludes `backend/.env`.
- The root Docker build context excludes local logs, caches, virtual environments and secrets.
- The Super Admin build context excludes `.env`, PEM/key files and generated artifacts.
- `render.yaml` contains no secret values or private PEM contents.

## Signing and encryption

- Ed25519 private keys must remain outside Git.
- MFA and backup Fernet keys must be separate.
- JWT and Flask secrets must be separate.
- Render secret files must be used for private keys.

## Static exposure

No known secret-bearing file is served as a static route.
