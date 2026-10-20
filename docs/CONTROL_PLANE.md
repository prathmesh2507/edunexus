# Control Plane

The legacy institutional `/platform` authentication API has been retired. The
institutional application does not accept platform-owner credentials and does
not issue platform-owner tokens. Platform authentication, MFA, audit records,
and licensing administration belong to the separately deployed Super Admin
application and its independent database.

Set `TELEMETRY_ENABLED=false` by default. If telemetry is enabled, transmit only
institution ID, installation ID, version, health, license status and optional
aggregate storage metrics. Database credentials, documents and academic records
must never be transmitted.

## Standalone Super Admin

The separately deployed control-plane implementation is
under [`super-admin/`](../super-admin/README.md). It has a dedicated database,
user namespace, TOTP MFA, database-backed platform roles, signing keys,
deployment registry, support records, releases, and a standalone dashboard.
It does not connect to institution databases. See its
[installation](../super-admin/docs/INSTALLATION.md),
[security model](../super-admin/docs/SECURITY.md), and current
[verification status](TESTING_REPORT.md).
