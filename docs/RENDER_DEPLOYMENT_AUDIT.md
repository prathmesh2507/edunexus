# Render Deployment Audit

## Repository entry points

- Institutional Docker context: repository root.
- Institutional Dockerfile: `backend/Dockerfile`.
- Institutional application: `backend/app.py`, migration directory `backend/migrations`.
- Institutional migration head: `b6e4f1a9c203`.
- Super Admin Docker context: `super-admin/`.
- Super Admin Dockerfile: `super-admin/backend/Dockerfile`.
- Super Admin application: `super-admin/backend/app.py`, migration directory `super-admin/backend/migrations`.
- Super Admin migration head: `d2c8e4a71035`.

## Docker compatibility

- Both Dockerfiles install PostgreSQL 16 client tools.
- Both Dockerfiles run as non-root users.
- Both Dockerfiles now bind Gunicorn to Render's dynamic `PORT`, with fixed local defaults.
- Both Dockerfiles serve static frontend assets through Flask.
- Super Admin and institutional startup remain independent processes.

## Health endpoints

- Institutional: `/health/live`, `/health/ready`
- Super Admin: `/health/live`, `/health/ready`
- Readiness checks PostgreSQL.
- Readiness also pings Redis when `REDIS_URL` or `RATELIMIT_STORAGE_URI` is Redis-backed.

## Storage and backups

- Institutional uploads default to `/data/uploads`.
- Institutional backups default to `/data/backups`.
- Super Admin artifacts default to `/data/artifacts`.
- Super Admin backups default to `/data/backups`.
- Render persistent disks are declared for staging; S3/object storage can replace or supplement local storage.

## Production configuration

- Institutional production requires PostgreSQL, Redis, HTTPS `APP_URL`, trusted hosts, secure cookies, MFA Fernet key and backup Fernet key.
- Institutional S3 mode requires `S3_BUCKET`, `S3_ACCESS_KEY` and `S3_SECRET_KEY`.
- Super Admin production requires PostgreSQL, Redis, separate secrets, platform MFA and backup Fernet keys, public URL, trusted hosts and all Ed25519 key-file paths.

## Known external blockers

- SMTP credentials.
- DNS/TLS/custom domains.
- S3-compatible credentials.
- Operator-managed signing keys.

## Local validation performed

- Official Docker schema sections in `render.yaml` were validated against the downloaded Render 2025/2026 Blueprint JSON schema for web, Key Value and PostgreSQL resources.
- Both official Docker images built successfully.
- Institutional and Super Admin migration chains reached their heads against separate fresh PostgreSQL 16 databases.
- Both images started with dynamic `PORT` values and returned live/ready HTTP responses.
- Readiness succeeded with separate PostgreSQL and Redis dependencies.
- Institution readiness returned HTTP 200 and `/` returned HTTP 200 while the disposable Super Admin runtime was stopped.
- Institutional offline suite: 51 tests, 40 passed, 11 PostgreSQL opt-in skipped.
- Super Admin offline suite: 12 tests, 11 passed, 1 PostgreSQL opt-in skipped.

## Final classification

**READY FOR RENDER RESOURCE PROVISIONING**

The repository-side Blueprint, Docker compatibility, migration paths, health checks and documentation are prepared. No Render account, paid resource or public deployment was authorized.
- Render account and workspace authorization.

