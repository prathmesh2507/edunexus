# Control Plane

The optional `/platform` API uses separate platform-owner credentials:
`PLATFORM_OWNER_USERNAME`, `PLATFORM_OWNER_PASSWORD_HASH` and
`PLATFORM_OWNER_TOTP_SECRET`. Login requires password plus a 30-second TOTP
code and returns a platform-only bearer token. Platform audit events are logged
and persisted to `platform_audit_events` when PostgreSQL is active.

The platform API is independent of institutional databases and exposes no
academic-record routes.
Set `TELEMETRY_ENABLED=false` by default. If telemetry is enabled, transmit only
institution ID, installation ID, version, health, license status and optional
aggregate storage metrics. Database credentials, documents and academic records
must never be transmitted.

## Standalone Super Admin

The separately deployed control-plane implementation is
under [`super-admin/`](../super-admin/README.md). It has a dedicated database,
user namespace, TOTP MFA, database-backed platform roles, signing keys,
deployment registry, support records, releases, and a standalone dashboard.
It is not the embedded `/platform` API described above and does not connect to
institution databases. See its [installation](../super-admin/docs/INSTALLATION.md),
[security model](../super-admin/docs/SECURITY.md), and current
[verification status](TESTING_REPORT.md).
