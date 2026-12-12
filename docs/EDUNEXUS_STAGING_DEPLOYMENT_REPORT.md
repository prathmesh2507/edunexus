# EduNexus Staging Deployment Report

## Status

**NOT DEPLOYED — staging infrastructure and credentials were not supplied.**

All local deployment preparation is complete enough to create isolated staging resources, but no public or operator-authorized staging environment was modified.

## Docker verification

- Institutional Docker image built successfully.
- Super Admin Docker image built successfully.
- PostgreSQL 16 client tools are included in the institutional image and Super Admin image.
- Non-root runtime configuration is present.
- Upload and artifact directories are created and ownership-configured.

## Compose verification

Both Compose files require private environment files and externally managed key files.

Required external staging values include:

- Unique institutional PostgreSQL credentials.
- Unique platform PostgreSQL credentials.
- Unique Redis passwords.
- Flask and JWT secrets.
- Fernet backup keys.
- Fernet MFA key.
- Three distinct Ed25519 signing key pairs.
- HTTPS application URLs.
- Explicit trusted hosts.
- SMTP credentials when email is enabled.
- S3-compatible credentials if object storage is enabled.
- DNS and TLS configuration.

## Health and runtime

Previously executed disposable Compose/runtime checks returned HTTP 200 for institutional and Super Admin health/frontends. No staging deployment was started in this execution pass.

## Remaining deployment blockers

- No staging DNS domain or TLS certificate.
- No staging SMTP provider credentials.
- No staging object-storage endpoint.
- No operator-approved signing-key custody.
- No public staging database credentials.
- No browser E2E environment against a deployed staging host.
