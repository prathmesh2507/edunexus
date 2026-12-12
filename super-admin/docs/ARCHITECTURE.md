# Architecture and isolation

The control plane is an independent Flask service and PostgreSQL database. It
does not reuse institutional authentication, SQLAlchemy metadata, migrations,
or database connections. The control-plane schema contains administrative
registries, users and sessions, role permissions, plans and licenses,
deployment metadata and heartbeats, support records, releases, update jobs,
notifications, and audit events. It has no academic tables.

Each registered installation receives a random deployment credential once.
The database stores only its SHA-256 hash. Heartbeat and update-agent calls
must present both the installation ID and this credential. API scoping checks
that a job and artifact belong to the authenticated installation.

Telemetry is off globally by default and each installation must separately
opt in. Only the documented health/version/storage/database-connectivity
fields are accepted; academic data and arbitrary fields are rejected.
Institutional records and credentials must never be submitted to onboarding,
support, telemetry, or deployment APIs.

The control plane provides registration, licensing, support, signed release
metadata, and update-agent pull APIs. It does not remotely connect to
institutions, provision their application databases, execute releases, or
perform institution-side migrations.

## Deployment boundary

Use a unique `.env`, PostgreSQL password, database volume, signing keys, MFA
encryption key, and artifact volume for each platform environment. The Compose
stack binds its HTTP port to loopback; configure TLS and access control at a
reverse proxy for remote use. Never expose the development port directly to
the public internet.
