# Security model and operational limits

- Platform users are independent of institutional Manager/Admin accounts.
- Login requires a password and TOTP. Passwords are bcrypt hashes; TOTP secrets
  are Fernet-encrypted with `PLATFORM_MFA_ENCRYPTION_KEY`; recovery codes are
  hashed and single-use.
- Bearer sessions expire after 15 minutes and are checked against revocable
  server-side session rows. Login attempts are rate limited and lock out after
  repeated failures.
- Roles and their permissions are stored in the platform database. The
  `SUPER_MANAGER` role is immutable through the role API; other role
  permissions can be changed by a Super Manager.
- Sensitive administrative changes are audit logged. Never put secrets,
  database connection information, academic records, or support access
  credentials in notes or free-form onboarding data.
- License and release signatures use Ed25519. Both key pairs are mounted
  read-only from external files and checked for a public/private match at
  application startup. Never copy a production private key into the repository
  or institution deployments.
- Deployment credentials are returned once and stored as hashes. Treat them
  as passwords and rotate by revoking and re-registering an installation.
- Telemetry is disabled by default globally and per deployment.
- The Compose service binds to loopback. A TLS reverse proxy and network
  restrictions are required before remote exposure.

## Not provided

The current service does not provide external identity-provider integration,
hardware security key/WebAuthn MFA, email delivery, payment processing, an
institution-facing support portal, support impersonation grants, automated
institution provisioning, or a software installer/rollback agent. TOTP is
the available MFA implementation. The update API can authorize a pull job and
accept status reports; an institution-side agent must do the actual work.
