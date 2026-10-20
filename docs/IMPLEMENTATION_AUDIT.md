# Implementation Audit

## Existing architecture
EduNexus is a Flask application that serves the vanilla frontend from `frontend/`.
Authentication and role workflows were originally MongoDB-backed. A SQLAlchemy
relational model set and many PostgreSQL route branches now coexist with the
MongoDB compatibility path.

## Audited areas
- Backend routes: authentication, manager, admin, teacher, student, librarian,
  settings, setup and optional platform-owner API.
- Relational models: organizations, users, roles, permissions, departments,
  academic periods, courses, enrollments, attendance, marks, messages,
  library records, sessions, refresh tokens and audit records.
- Upload workflows remain present in route modules and are documented as
  requiring migration to the storage abstraction.
- PostgreSQL backup support uses `pg_dump`/`pg_restore`; MongoDB compatibility
  and export tooling remain available.

## Status
- **PostgreSQL:** substantially implemented for authentication and role
  workflows, but legacy MongoDB branches still exist in several route modules.
- **MongoDB:** compatibility path remains enabled for migration; production
  startup must not silently fall back to MongoDB when PostgreSQL is selected.
- **Security:** JWT sessions, refresh rotation and role decorators exist.
  Production secret validation and security headers were strengthened.
- **Storage:** local and S3-compatible interfaces exist; route integration is
  incremental and the existing route-specific file handling must be tested.
- **Licensing:** signed offline verification and a secure issuer utility exist.
- **Platform control plane:** optional API shell exists; it does not expose
  institution academic data.

## Deployment risks
- No real PostgreSQL instance or external credentials were supplied.
- Docker is not claimed tested until the image is built in the target environment.
- Production private signing keys must never be committed.
- APScheduler is retained only as compatibility; institution-managed external
  schedulers are documented for production backups.
