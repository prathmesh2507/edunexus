# Implementation Audit

## Latest implementation pass

- Institutional migration head: `b6e4f1a9c203`
- Super Admin migration head: `d2c8e4a71035`
- Examination scheduling and publication status implemented.
- Student requests support profile, leave, document, academic and general workflows.
- Student mark routes expose only published assessment results.
- Super Admin platform database/artifact backup metadata and encrypted backup workflows added.
- Both official Docker images build from source and include matching PostgreSQL 16 client tools.
- Institutional live PostgreSQL suite passed 51/51 inside the official image.
- Super Admin live PostgreSQL suite passed 12/12.


## Architecture

The institutional application uses PostgreSQL through SQLAlchemy/Alembic.
Every institution requires its own database, credentials, uploads, and
deployment. The Super Admin control plane has its own PostgreSQL application
and data boundary; it must not store academic records.

MongoDB packages and query code are absent from institutional application
startup and normal route modules. The only remaining Python MongoDB client is
the explicitly optional `backend/utils/mongo_to_postgres.py` legacy exporter.
It exports selected documents to JSON and source counts; it is not a relational
importer and has not migrated institutional data.

## Current status

- **PostgreSQL runtime:** implemented as the only institutional backend.
  PostgreSQL-opt-in integration tests require a disposable real database and
  exercise selected routes; they do not prove every workflow works on
  PostgreSQL.
- **Institutional routes:** normal startup and route modules no longer import
  or query MongoDB. Manager/admin, teacher, student, librarian, attendance,
  marks, resource and backup workflows have selected PostgreSQL coverage.
  Route-wide behavior and less-used endpoints still need workflow-by-workflow
  verification.
- **Account provisioning:** Manager-only API authorization is implemented for
  Admin, Teacher, Student, and Librarian creation. Selected PostgreSQL tests
  verify Manager provisioning and reject unauthorized Admin attempts. The
  full account activation, email verification, password reset, and CSV/Excel
  bulk student import workflows remain incomplete.
- **Storage and backups:** selected local resource upload/download/delete
  paths pass PostgreSQL integration tests. Encrypted database backup/staging
  restore and encrypted uploaded-file staging restore/retention are tested.
  Object-storage backups and coordinated database/file reference consistency
  are not implemented or verified.
- **Licensing and control plane:** separate PostgreSQL control-plane models,
  Ed25519 licensing, MFA, audit, and invitation code exist. Offline license
  checks and scoped control-plane tests pass; complete cross-application
  invitation and production license activation/revocation remain unverified.
- **Production configuration:** institutional Compose uses PostgreSQL and an
  internal Redis service for shared rate limits. Production requires HTTPS
  public URLs, explicit trusted hosts, secure cookies, a valid backup Fernet
  key, and externally mounted signing keys. External TLS termination and SMTP
  have not been verified.

## Risks and external requirements

- No institution-owned MongoDB dataset was supplied. The exporter cannot
  perform relational import, relationship mapping, conflict detection, or
  resumable migration.
- A pre-existing `edunexus-mongo-1` Docker container remained running on the
  host. Its consumers were not inspected and it was not stopped; verify its
  owner, clients, and data backups before retiring it.
- Production PostgreSQL credentials, signing keys, SMTP, S3/object-storage
  credentials, reverse-proxy/TLS configuration, and a production backup key
  must be supplied and tested by the operator.
- The institutional Compose configuration provides Redis-backed rate limiting
  in the disposable deployment checks. Production Redis availability,
  external TLS, SMTP delivery, key rotation, and monitoring were not validated.
- The current PostgreSQL integration evidence is 9 institutional tests and
  one Super Admin integration test from its separate disposable database;
  neither suite covers all APIs or a public production deployment.
- Do not apply unverified schema changes to production, restore into an active
  database, or delete existing Docker volumes.
- Read [the testing report](TESTING_REPORT.md) for executed tests and exact
  remaining blockers.
