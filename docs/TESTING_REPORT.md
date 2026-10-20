# Testing Report

## Current verification snapshot

This report covers the current worktree. Passing checks establish only the
specific behavior listed below; EduNexus is **not production-ready**.

### Executed verification

- Institutional migrations ran from an empty disposable PostgreSQL 16 database
  through revision `4b1f8d2a6c90`. The full live PostgreSQL opt-in suite passed
  **10/10** inside `edunexus-institutional:test`, including encrypted database
  and uploaded-file backup, staging restore, and retention checks.
  It exercises authentication/session revocation, Manager provisioning,
  signed first-Manager invitation acceptance and MFA, courses/teacher
  assignments, attendance/marks, librarian loans/fines, teacher resource
  upload and enrolled-student download/delete, encrypted database backup and
  staging restore, and encrypted uploaded-file backup/restore/retention.
- The PostgreSQL backup test used client utilities matching PostgreSQL 16.
  A prior host run with PostgreSQL 18 utilities against PostgreSQL 16 failed
  on a version-specific restore command; the backup code now rejects a client
  major-version mismatch before invoking the utility.
- Latest complete institutional offline suite: **39 passed, 10 PostgreSQL-opt-in
  skipped**. Focused relational/authentication suite: **34 passed**.
- Latest complete Super Admin offline suite: **10 passed, 1 PostgreSQL-opt-in
  skipped**. Its isolated PostgreSQL integration test previously passed
  **1/1** against the disposable Super Admin Compose database; Super Admin
  application code was unchanged in this follow-up.
- Fresh Super Admin PostgreSQL migration reached `1c9a7f3e5b42`. Its live
  test checks health, authentication/MFA, sessions, audit records, and absence
  of institutional academic tables.
- All three Compose files parsed successfully using disposable test
  environment files. The current disposable institutional source-mounted
  container and Super Admin test stack returned HTTP 200 for `/health/ready`
  and `/`. The institutional check used an existing backend image with current
  source bind-mounted; the official institutional image build was not completed.
- The earlier disposable institutional container check also verified invalid
  login rejection and Redis-backed Flask-Limiter storage. The Super Admin test
  Compose stack was built and started. These are not production infrastructure
  or external TLS/SMTP checks.
- `git diff --check`, focused Pylance syntax checks, and a route-decorator
  comparison against the baseline passed. No route decorator was removed in
  the audited institutional route modules.
- No production credentials, private keys, academic records, or active
  databases were used. Existing user containers and volumes were not changed.

### MongoDB reference audit

- **Optional exporter:** `backend/utils/mongo_to_postgres.py` is the only
  institutional Python module importing `pymongo.MongoClient` and
  `bson.json_util`. It reads a configured legacy source and exports selected
  documents/counts to JSON; it does not write PostgreSQL rows.
- **Optional dependencies:** `backend/requirements-legacy-import.txt` contains
  the legacy MongoDB client/DNS packages. Neither institutional nor root base
  requirements include them.
- **Documentation:** `backend/DATABASE_SETUP.md` and
  `docs/DATABASE_MIGRATION.md` document the optional exporter and its limits.
  Other MongoDB mentions in the testing/audit documentation are historical or
  explicitly state that MongoDB is not a production backend.
- **Tests/configuration:** the institutional test suite intentionally checks
  that `DATABASE_BACKEND=mongodb` is rejected. Remaining
  `DATABASE_BACKEND` references in app/config/routes select or guard the
  PostgreSQL implementation; they do not initialize MongoDB or issue MongoDB
  queries.
- Repository search for `MongoClient`, `PyMongo`, `pymongo`, `bson`, `mongo.db`,
  `MONGO_URI`, and `DATABASE_BACKEND` found no MongoDB runtime import,
  connection, or query outside the optional exporter.
- Legacy Department, Library, and attendance model helpers containing MongoDB
  collection/filter assumptions were removed or confirmed dead. The remaining
  repository match is only `backend/utils/mongo_to_postgres.py`.

### Current feature classification

| Area | Status | Evidence / remaining limit |
| --- | --- | --- |
| PostgreSQL-only institutional runtime boundary | **COMPLETED AND INTEGRATION-TESTED** | No MongoDB client, connection, or query remains in normal institutional startup or route modules. Startup/health and the listed PostgreSQL workflows were exercised. Route-by-route business coverage is not complete. |
| Institutional PostgreSQL migration and tested workflows | **COMPLETED AND INTEGRATION-TESTED** for the listed workflows | Fresh migration to `4b1f8d2a6c90`; 10 live PostgreSQL integration tests passed in the official image. Route-by-route coverage is not complete. |
| Super Admin PostgreSQL separation and tested workflows | **COMPLETED AND INTEGRATION-TESTED** for the listed workflows | Independent PostgreSQL migration to `1c9a7f3e5b42`; live test verified the platform schema does not contain institutional academic tables. No full public API academic-record penetration test was run. |
| Separate institutional installations and cross-institution API authorization | **IMPLEMENTED BUT NOT VERIFIED** against the current full route set | Compose uses independent databases/credentials and earlier foundation tests rejected a token across two installations. That isolation test was not rerun after the route migration. |
| Manager-only creation of Admin, Teacher, Student, and Librarian accounts | **COMPLETED AND INTEGRATION-TESTED** for the tested endpoints | Manager provisioning is inactive-account plus activation-email based. Existing relational tests cover Teacher/Student/Admin/Librarian authorization; no default password is accepted or created. |
| First-Manager signed invitation and local acceptance | **COMPLETED AND INTEGRATION-TESTED** for local acceptance | PostgreSQL tests cover institution matching, single use/replay rejection, MFA enrollment, and login. The end-to-end Super Admin issuance-to-institution acceptance/revocation flow was not run. |
| Account activation, email verification, password reset/recovery | **IMPLEMENTED BUT NOT VERIFIED** end-to-end | Purpose-scoped SHA-256 token digests, expiry, replay protection, account activation, email verification, password reset, session revocation and audit events are implemented. Focused relational tests passed. SMTP delivery and a live mail provider remain externally unverified. |
| Student CSV/Excel bulk import with preview and row reports | **IMPLEMENTED BUT NOT VERIFIED** against PostgreSQL | CSV/XLSX preview, required-field and institution-scope validation, duplicate detection, row-level errors, 500-row limit and atomic import are implemented. The live PostgreSQL import test is included in the 10-test suite; SMTP activation delivery was mocked. |
| MongoDB runtime dependencies | **COMPLETED AND INTEGRATION-TESTED** as removed | `pymongo`/`bson` remain only in the optional legacy export utility and its separate requirements. `DATABASE_BACKEND` references are PostgreSQL configuration/guards or tests/docs, not a MongoDB runtime. |
| Pre-existing Docker MongoDB service | **BLOCKED BY EXTERNAL REQUIREMENT** | Read-only inventory identified `edunexus-mongo-1`, image `mongo:6`, project `edunexus`, volume `edunexus_mongo-data`, network peer `edunexus-web-1`, and 20 collections/43 estimated objects in `edunexus`. It was not stopped or modified. Retirement requires owner approval and backup/migration validation. |
| Legacy MongoDB-to-PostgreSQL data migration | **PARTIALLY IMPLEMENTED** | The optional utility exports JSON/counts; it does not import relational records, map IDs/relationships, detect conflicts, or resume. No institution-owned source data was supplied. |
| Local resource upload/download/delete | **COMPLETED AND INTEGRATION-TESTED** for the exercised course-resource path | PostgreSQL tests verify Teacher upload, enrolled Student download, and Teacher deletion. Object-storage providers and cross-institution storage isolation were not tested. |
| Encrypted database and uploaded-file backup/restore | **COMPLETED AND INTEGRATION-TESTED** for isolated staging operations | PostgreSQL tests validate encrypted dumps, restore only to a separate disposable database, encrypted local file archive restore into a fresh staging directory, and retention. Coordinated database/file reference reconciliation and S3 backup remain incomplete. |
| Licensing, control-plane RBAC/MFA, and revocation | **IMPLEMENTED BUT NOT VERIFIED** end-to-end | Offline tests cover signatures, altered/expired/invalid licenses, MFA, and RBAC. Production key custody, full institutional activation/expiry/revocation behavior, and cross-application operation were not verified. |
| Production configuration and rate limiting | **IMPLEMENTED BUT NOT VERIFIED** for a real deployment | Production checks require PostgreSQL, Redis, HTTPS `APP_URL`, explicit trusted hosts, secure cookies, a Fernet backup key, and external signing-key mounts. Redis-backed limiting was observed in a disposable container; external TLS, SMTP, monitoring, and key rotation were not tested. |
| Docker deployment | **COMPLETED AND INTEGRATION-TESTED** for disposable stacks | The official institutional image built and included PostgreSQL 16 client tools. Separate disposable institutional and Super Admin Compose projects reached healthy status, migrated to their heads, and remained healthy after restart. Their volumes were removed after verification; existing host volumes were untouched. |
| Overall production readiness | **PARTIALLY IMPLEMENTED** | Critical local implementation and integration evidence now exists, but real SMTP/TLS/licensing infrastructure, object storage, cross-institution route isolation, real data migration, and external key/monitoring operations remain unverified. |

### Remaining requirements and safe reproduction

- Complete live SMTP delivery testing and real cross-application invitation
  issuance/revocation acceptance before external account lifecycle readiness.
- Run a real cross-application invitation test with disposable independent
  Super Admin and institutional PostgreSQL databases, including online
  revocation and valid offline acceptance.
- Test file metadata authorization and institution-specific storage against
  separate installations; implement object-storage backup and coordinated
  database/file reconciliation if those are required by the deployment.
- The optional MongoDB utility is an exporter, not an importer. A safe data
  migration remains blocked until an institution supplies a verified backup
  and approves a non-destructive dry run.
- Finish the official institutional image build and clean full-stack start.
  Production TLS termination, SMTP, signing-key custody/rotation, monitoring,
  and backups require operator infrastructure and credentials.
- A pre-existing `edunexus-mongo-1` container remains running in the host
  Docker environment. Its ownership and consumers are unknown; verify and
  retire it separately only after confirming backups and dependencies.
- Keep all integration targets disposable. Never restore into an active
  institutional or production database, remove an existing volume, or use
  production keys in a test.

To reproduce the offline suites, run from each application's `backend`
directory:

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```

For PostgreSQL integration, set `RUN_POSTGRES_INTEGRATION_TESTS=1` and
`TEST_DATABASE_URL` (institutional) or
`RUN_SUPER_ADMIN_POSTGRES_INTEGRATION_TESTS=1` and
`SUPER_ADMIN_TEST_DATABASE_URL` (Super Admin) to a disposable PostgreSQL
database whose name contains `test`. Apply that application's Alembic
migrations first. The institutional backup tests require `pg_dump` and
`pg_restore` matching the PostgreSQL server's major version. The tests reject
SQLite URLs and database names that do not identify test databases.

## Phase 2 — PostgreSQL foundation (historical verification)

This section records the earlier Phase 2 foundation run. Its migration heads
and test counts predate the current snapshot above.

### Executed

- Docker Engine 29.9.2 and Compose 5.6.1 were available.
- Fresh institutional migrations succeeded on PostgreSQL 16.6 at
  `f6a8b2c4d9e1`. An upgrade from `c2f71d9a4e10` preserved a seeded
  organization and reached the same head.
- Fresh Super Admin migrations succeeded on a separate PostgreSQL 16.6
  instance at `537d7c3de048`. An upgrade from `b46843ec5982` preserved a
  seeded platform user and reached the same head.
- `flask db check` reported no model drift for either application's fresh
  PostgreSQL schema. Institutional schema inspection found 36 public tables,
  54 foreign keys, and validated composite tenant foreign keys. Super Admin
  had 17 public tables and 14 foreign keys; no academic tables were present.
- Institutional and Super Admin production-mode application factories
  connected to their configured PostgreSQL databases; both liveness and
  readiness endpoints returned HTTP 200.
- The institutional PostgreSQL integration suite ran **7/7 passing**, including
  role authentication, manager/admin/teacher/librarian CRUD, encrypted database
  backup, and restoration into a newly created disposable staging database.
- The Super Admin PostgreSQL integration test ran **1/1 passing** for schema
  isolation, readiness, MFA login, database session persistence, audit logging,
  and CRUD.
- Full institutional unit suite: **35 passed, 7 PostgreSQL-opt-in skipped**.
  Full Super Admin unit suite: **9 passed, 1 PostgreSQL-opt-in skipped**.
- All three Compose configurations parsed. Institutional and Super Admin
  images built and started; the alternate institutional deployment Compose
  file also built and started a second isolated installation. PostgreSQL,
  Redis (platform only), API readiness, and frontend HTTP checks passed.
- Two disposable institutional installations used separate Compose projects,
  database services/credentials, and application/JWT secrets. Both accepted a
  same-email test account locally; a token from installation A was rejected by
  installation B with HTTP 401.
- Named PostgreSQL volumes retained marker rows and Alembic head revisions
  after Compose container recreation for the institutional and platform
  stacks. No existing databases, volumes, or institutional datasets were used.

### Historical classification

| Area | Status | Evidence / remaining limit |
| --- | --- | --- |
| Institutional PostgreSQL foundation | **COMPLETED AND INTEGRATION-TESTED** | Fresh/upgrade migrations, schema drift check, production startup, readiness, and seven live PostgreSQL workflow tests. This is not completion of every route. |
| Super Admin PostgreSQL foundation and academic-data boundary | **COMPLETED AND INTEGRATION-TESTED** | Separate PostgreSQL service/credentials, schema check, no academic tables, readiness, MFA login, session and audit CRUD. Full control-plane workflow acceptance is broader than this test. |
| Dedicated institutional database and API token isolation | **COMPLETED AND INTEGRATION-TESTED** for the two disposable installations tested | Different Compose databases and credentials; cross-install token rejected. This does not substitute for route-by-route Phase 3 authorization testing. |
| Remaining MongoDB-dependent runtime routes | **PARTIALLY IMPLEMENTED** | Existing PostgreSQL route branches remain incomplete; Phase 3 must complete and test the remaining workflows. |
| Legacy MongoDB data import | **BLOCKED BY EXTERNAL REQUIREMENT** | No institution-owned source dataset was supplied for a safe dry-run and record/relationship validation. |
| Schema cleanup and hardening | **PARTIALLY IMPLEMENTED** | Existing nullable organization/global rows are retained. Before adding stricter constraints, audit/backfill legacy data. `user_roles` has a unique constraint including nullable `scope_id`, which PostgreSQL permits to duplicate when null; case-sensitive email uniqueness and naive UTC datetime call sites also need a data/behavior review. |
| Encrypted institutional database backup and restore | **COMPLETED AND INTEGRATION-TESTED** | The PostgreSQL suite created a validated encrypted dump and restored it into a newly created disposable staging database. Uploaded-file backup and retention were not tested. |
| File metadata and storage-provider operations | **IMPLEMENTED BUT NOT VERIFIED** in this Phase 2 run | Route-wide upload/download/delete, restart persistence, and provider-isolation checks remain outstanding. |
| Licensing end-to-end activation | **IMPLEMENTED BUT NOT VERIFIED** in this Phase 2 run | No external issuer/activation integration was run in Phase 2. |
| Super Admin full production workflow and credential operations | **IMPLEMENTED BUT NOT VERIFIED** end-to-end | Unit tests and the scoped live PostgreSQL auth/CRUD test passed; production owner bootstrap and an institution-side deployment were not exercised. |
| Production readiness | **PARTIALLY IMPLEMENTED** | PostgreSQL foundation is verified, but route migration, real institutional-data validation, schema cleanup decisions, and operational production requirements remain. |

### Historical risks and external requirements

- Do not apply stricter `NOT NULL`, case-folded uniqueness, or nullable-scope
  uniqueness constraints until existing installation data is inventoried and
  any conflicts are cleaned up. No schema migration was added in this phase.
- Institutional models use timezone-aware PostgreSQL timestamps, while legacy
  route code still has naive `datetime.utcnow()` call sites. Workflow tests
  passed, but a full timezone normalization audit remains.
- At the time of this historical Phase 2 run, institutional Compose used
  in-memory rate-limit storage. The current Compose configuration supplies
  Redis-backed storage, but production Redis operations still require
  operator verification.
- A real MongoDB institutional dataset, production database credentials,
  production signing keys, TLS/reverse proxy, monitoring, and operator
  backup/restore policy are external requirements. No production key or
  institutional data was used.

### Reproduction commands

Use private environment files with **disposable** database names containing
`test`; never point integration tests at production:

```powershell
# Institutional stack
docker compose --env-file backend\.env -p institution -f docker-compose.yml config --quiet
docker compose --env-file backend\.env -p institution -f docker-compose.yml up --build -d
docker compose --env-file backend\.env -p institution -f docker-compose.yml exec -T web flask db upgrade
docker compose --env-file backend\.env -p institution -f docker-compose.yml exec -T -e RUN_POSTGRES_INTEGRATION_TESTS=1 -e TEST_DATABASE_URL="<disposable PostgreSQL test URL on host postgres>" web python -m unittest tests.test_postgres_integration -v

# Independent Super Admin stack
docker compose --env-file super-admin\.env -p edunexus-platform -f super-admin\deployment\docker-compose.yml config --quiet
docker compose --env-file super-admin\.env -p edunexus-platform -f super-admin\deployment\docker-compose.yml up --build -d
docker compose --env-file super-admin\.env -p edunexus-platform -f super-admin\deployment\docker-compose.yml exec -T control-plane flask db upgrade
docker compose --env-file super-admin\.env -p edunexus-platform -f super-admin\deployment\docker-compose.yml exec -T -e RUN_SUPER_ADMIN_POSTGRES_INTEGRATION_TESTS=1 -e SUPER_ADMIN_TEST_DATABASE_URL="<disposable platform PostgreSQL test URL on host platform-postgres>" control-plane python -m unittest tests.test_postgres_integration -v
```

The Super Admin integration suite needs
`RUN_SUPER_ADMIN_POSTGRES_INTEGRATION_TESTS=1` and
`SUPER_ADMIN_TEST_DATABASE_URL`; the institutional suite needs
`RUN_POSTGRES_INTEGRATION_TESTS=1` and `TEST_DATABASE_URL`. Both test modules
reject non-PostgreSQL URLs and database names that do not identify a test DB.

## Previous readiness-pass evidence (historical; not all re-run in Phase 2)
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

## Previous readiness-pass classification (historical)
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

## Previous readiness-pass commands (historical)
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

## Previous standalone Super Admin completion pass (historical evidence)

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
