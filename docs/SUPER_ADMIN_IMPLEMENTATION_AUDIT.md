# Super Admin Implementation Audit and Pre-change Checkpoint

## Checkpoint

- Repository: `prathmesh2507/edunexus`
- Baseline commit: `5f18132` (`completed the verification & testing layer`)
- Worktree was clean before this audit file was created.
- This checkpoint preserves the existing institutional application as-is.
- No institution-owned academic records, credentials, or database dumps were
  read or copied for this audit.

## Existing repository

- Institutional backend: Flask application in `backend/`, including SQLAlchemy,
  Alembic migrations, institutional routes and legacy MongoDB compatibility.
- Institutional frontend: vanilla HTML/CSS/JavaScript in `frontend/`.
- Existing institutional deployment: root `docker-compose.yml` and the
  `deployment/` configuration. PostgreSQL, application, uploads and backups
  have separate named volumes.
- Existing engineering/testing documentation: `docs/`, including architecture,
  database migration, backup/restore, licensing, security and testing reports.

## Relevant existing implementation

- `backend/routes/platform_routes.py` currently provides `/platform/login`
  and `/platform/health` inside the institutional application. Login compares
  configured username and bcrypt password hash and accepts a configured TOTP
  secret; the access token uses the institutional JWT configuration.
- `backend/models/relational.py` contains institutional organizations, users,
  academic models, licensing metadata and platform audit events. This database
  is not an acceptable store for the separately hosted Super Admin system.
- `backend/services/licensing.py` verifies the existing Ed25519 signed JSON
  payload format. `backend/utils/license_issuer.py` issues that format offline
  from a PEM private key. The existing private key is not available in the
  repository.
- Institutional telemetry is configured disabled by default.
- There is no `super-admin/` application, independent platform database,
  platform-user model, role-permission model, institution registry, release
  registry, support system, or Super Admin frontend.
- Existing deployment Docker Compose is solely for the institution's
  application and database. The new control plane must have independent
  compose configuration and volumes.

## Reuse and separation decisions

- Keep the institutional application, database, migrations, routes and
  frontend isolated and avoid extending its `/platform` endpoint for dashboard
  or registration data.
- Build the Super Admin service in a separate `super-admin/` directory, with
  independent configuration, models, migrations, APIs, frontend, Dockerfile,
  Compose file and tests.
- Preserve the institutional Ed25519 license wire format and canonical
  payload/signature behavior. Keep the platform signing private key external
  to the repository and out of institution deployments.
- The control plane will store institution registration and permitted
  operational metadata only. It will not connect to institution academic
  databases or accept their database URI, credentials, dumps or academic
  records.
- First-time platform-owner creation must be an explicit local bootstrap
  operation; no default username or password will be shipped.

## Scope and verification limits at audit time

- The previous `docs/TESTING_REPORT.md` records 33 offline tests and 7 real
  PostgreSQL integration tests for the institutional app. Those results do not
  validate a new Super Admin service.
- The prior test report also records two isolated disposable institution
  database credentials and migrations. Those tests are not a substitute for
  the platform's independent database or real institution onboarding.
- No production signing key, SMTP service, public host, or institution-owned
  deployment is available. Tests must use disposable databases and generated
  test keys only.
- Requirements for fully automated remote updates, email delivery, external
  deployment health, and temporary support access will require external
  installation agents/credentials and explicit institution consent. They must
  not be represented as complete without that evidence.

## Implementation status

At checkpoint time, the standalone Super Admin application described in the
request is **NOT IMPLEMENTED**. This document is the pre-change baseline;
subsequent implementation and verification results belong in the final testing
report.
