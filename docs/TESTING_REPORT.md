# Testing Report

## Executed
- Backend Python compile check: passed.
- Frontend JavaScript syntax check: passed.
- Offline backend suite: 33 passed, 7 external/PostgreSQL opt-in tests skipped
  in the host run.
- Real PostgreSQL integration suite: 7 passed against PostgreSQL 16.6.
- PostgreSQL migration chain: all migrations applied through
  `f6a8b2c4d9e1`; 35 public tables and 54 foreign keys were verified.
- Docker Compose configuration: parsed successfully.
- Docker web and PostgreSQL images: built successfully.
- Docker services: PostgreSQL and web started; live and ready health endpoints
  returned HTTP 200.
- Frontend: `/` returned HTTP 200 and the EduNexus login page.
- Encrypted database backup and isolated staging restore: passed.
- PostgreSQL CRUD for authentication, manager, admin, librarian and teacher
  workflows: passed.
- Two disposable institution databases and roles:
  `institution_a_test` / `institution_a_login` and
  `institution_b_test` / `institution_b_login` were migrated to
  `f6a8b2c4d9e1`; institution A was denied CONNECT to institution B after
  database and public-schema grants were isolated.
- Storage and Ed25519 license unit tests: passed.
- Platform MFA and control-plane isolation tests: added and included in the
  offline suite.

## Classification
- PostgreSQL migration and workflow integration:
  **COMPLETED AND INTEGRATION-TESTED**
- Institutional tenant database relationships and API authorization:
  **COMPLETED AND INTEGRATION-TESTED** for the implemented tenant boundaries;
  independent installations require separate deployment credentials and URLs.
- Storage abstraction and PostgreSQL resource metadata:
  **COMPLETED AND INTEGRATION-TESTED** for local/S3 interfaces and teacher
  resource upload/download/delete; route-wide legacy MongoDB compatibility
  remains outside the real PostgreSQL suite.
- Encrypted database backup and isolated restore:
  **COMPLETED AND INTEGRATION-TESTED** with Fernet-encrypted `.dump.enc`
  archives and a separately created staging database.
- Uploaded-file backup and retention:
  **IMPLEMENTED BUT NOT VERIFIED** end-to-end with a real institutional volume.
- Licensing:
  **IMPLEMENTED BUT NOT VERIFIED** end-to-end with an external issuer
  private key; generated test key pairs and signatures are tested offline.
- Platform MFA and audit logging:
  **IMPLEMENTED BUT NOT VERIFIED** with external deployment credentials.
- Docker deployment:
  **COMPLETED AND INTEGRATION-TESTED** on Docker Engine 29.9.2.
- MongoDB institutional data migration:
  **PARTIALLY IMPLEMENTED**; compatibility remains, but no institution-owned
  MongoDB dataset was supplied for real validation.

## External remaining dependencies
- Deployments need unique PostgreSQL credentials/databases, unique upload
  volumes, license public/private key custody and platform-owner TOTP secrets.
- Production private Ed25519 keys must remain outside the repository.
- A real SMTP, S3/R2, backup scheduler and telemetry endpoint are external.

## Exact verification commands
```powershell
docker compose config
docker compose build
docker compose up -d postgres
docker compose exec -T web flask db upgrade
docker compose exec -T web flask db current
docker compose exec -T web python -m unittest tests.test_postgres_integration -v
Set-Location backend
python -m unittest discover -s tests -p 'test_*.py' -v
```

## Standalone Super Admin control plane — completion pass

The results below apply to the separately deployed `super-admin/` service and
do not replace or expand the institutional application results above.

### Executed evidence

- Focused Super Admin suite: **8 tests passed**. It covers one-time bootstrap,
  password+TOTP login,
  session revocation, RBAC changes persisted in the database, institution and
  license flows, expiration rejection, modified payload/signature rejection,
  deployment-scoped update approval and artifact delivery, telemetry consent,
  release signing, and rejection of secret-bearing onboarding fields.
- Alembic upgrade executed against a disposable **PostgreSQL 16.6** service;
  current revision is `537d7c3de048`. PostgreSQL reported **17 public tables
  and 14 foreign keys**. Academic tables (`users`, `attendance_records`,
  `marks`) were absent.
- Live PostgreSQL API CRUD passed for platform MFA login, institution
  registration, subscription plan creation, Ed25519 license issue, deployment
  registration, and institution activation.
- Live PostgreSQL RBAC checks passed for database-backed role permission
  changes, immutable Super Manager permissions, authorization enforcement,
  and audit-log persistence.
- Live PostgreSQL update workflow passed for release upload/signing, manual
  institution approval, deployment-scoped artifact delivery, and artifact
  availability after control-plane restart.
- The dedicated Postgres/Redis/control-plane Compose stack built and started.
  Compose configuration parsed, all services became healthy, and `/`,
  `/health/ready` returned HTTP 200.
- PostgreSQL data and platform login persisted after restarting the dedicated
  stack. This verified database-volume persistence; the artifact volume was
  configured but artifact persistence across restart was not tested.
- Existing institutional backend suite from `backend/`: **33 passed, 7
  PostgreSQL-opt-in tests skipped** because `RUN_POSTGRES_INTEGRATION_TESTS`
  and `TEST_DATABASE_URL` were not provided for that suite.
- Frontend JavaScript syntax and Python compilation passed. The UI was not
  browser-driven; only its HTTP response was checked.
- No production keys or real institutional data were used. Disposable Ed25519
  keys, database credentials, and test records were used for this run.

### Feature classification

| Area | Status | Evidence / remaining limit |
| --- | --- | --- |
| Separate platform database and academic-data boundary | **COMPLETED AND INTEGRATION-TESTED** | Live Postgres migration, CRUD, schema inspection, and restart persistence; no academic tables or tenant DB connections. |
| Platform password/TOTP authentication and revocable sessions | **COMPLETED AND INTEGRATION-TESTED** | API login and MFA verified against PostgreSQL; focused tests cover logout/session revocation. Production bootstrap delivery procedure still needs an operator run. |
| Database-backed RBAC and audit events | **COMPLETED AND INTEGRATION-TESTED** | Role migration and permissions API, live PostgreSQL permission change/enforcement and audit event. |
| License issuance and signature validation | **COMPLETED AND INTEGRATION-TESTED** | Disposable test key; live PostgreSQL license issue, offline signature verification, expiry, altered payload, and invalid signature checks. Production private-key custody remains external. |
| Deployment registration and health metadata | **IMPLEMENTED BUT NOT VERIFIED** | Live registration tested; a real institution-side deployment and its operational credential lifecycle were not supplied. Telemetry remains disabled by default and requires opt-in. |
| Update job authorization and artifact scoping | **IMPLEMENTED BUT NOT VERIFIED** | PostgreSQL flow and cross-deployment denial tested; no real institution-side updater executes, migrates, rolls back, or reports real installs. |
| Release upload/signing and artifact persistence | **COMPLETED AND INTEGRATION-TESTED** | Live PostgreSQL upload, signing, manual approval and scoped download; artifact remained available after control-plane restart on the named volume. |
| Support and notification APIs | **PARTIALLY IMPLEMENTED** | Platform-side ticket/message data only; no institution-facing portal or email delivery. |
| Dashboard and browser workflows | **IMPLEMENTED BUT NOT VERIFIED** | Static JS syntax and HTTP 200 checked; no interactive browser or accessibility test. |
| Platform backups, encrypted restoration, and retention | **NOT IMPLEMENTED** | No control-plane backup/restore or retention workflow is included. This is separate from institutional backup functionality reported above. |
| Payment processing, external identity provider, WebAuthn, automatic provisioning | **NOT IMPLEMENTED** | No corresponding integrations are included. |
| Production readiness | **BLOCKED BY EXTERNAL REQUIREMENT** | Requires production key custody, unique deployed secrets, TLS/reverse proxy, monitoring, platform backup policy, and a real institution-side agent/acceptance test. |

### Remaining commands and external requirements

To deploy and initialize a new platform, create a private
`super-admin\.env`, supply the production PostgreSQL/Redis passwords, Fernet
MFA key, and externally managed license/release Ed25519 private-key files,
then run from the repository root:

```powershell
docker compose --env-file super-admin\.env -p edunexus-platform -f super-admin\deployment\docker-compose.yml config
docker compose --env-file super-admin\.env -p edunexus-platform -f super-admin\deployment\docker-compose.yml up --build -d
docker compose --env-file super-admin\.env -p edunexus-platform -f super-admin\deployment\docker-compose.yml exec -T control-plane flask db upgrade
docker compose --env-file super-admin\.env -p edunexus-platform -f super-admin\deployment\docker-compose.yml exec control-plane flask bootstrap-super-manager
```

These are deployment/owner-setup commands, not outstanding code-test claims.
Production operation additionally requires externally provided TLS termination,
secret/key custody and rotation, monitored backups for both PostgreSQL and
artifacts, and an institution-owned update agent. The platform currently does
not implement encrypted backups or scheduled retention for its own database.
