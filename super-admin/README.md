# EduNexus Super Admin

The Super Admin is a separately deployed platform control plane. Its PostgreSQL
database, users, MFA encryption key, JWT secrets, signing keys, artifact volume,
and network endpoint are independent from each institution's EduNexus
installation. It stores institution registration and opt-in deployment
metadata, not academic records or institutional database credentials.

## Docker deployment

Requirements: Docker Engine/Desktop with Compose, a unique `.env`, separate
Ed25519 license, release, and Manager-invitation key pairs held outside the
repository, SMTP configured for invitation delivery, and a Fernet MFA
encryption key.

1. Copy `.env.example` to `.env`. Replace every placeholder with unique random
   values, set `SUPER_ADMIN_DATABASE_URL` to the independent
   `platform-postgres` service (URL-encode its password), and set the signing
   key file paths to externally protected files. Set `CONTROL_PLANE_PUBLIC_URL`
   to an HTTPS URL and `TRUSTED_HOSTS` to its exact hostname plus
   `localhost,127.0.0.1` for container health checks.
2. Generate three separate Ed25519 PEM key pairs and a Fernet key. Keep all
   private keys outside source control and make secure backups.
3. Validate and start the independent platform stack:

   ```powershell
   docker compose --env-file super-admin\.env -p edunexus-platform -f super-admin\deployment\docker-compose.yml config --quiet
   docker compose --env-file super-admin\.env -p edunexus-platform -f super-admin\deployment\docker-compose.yml up --build -d
   docker compose --env-file super-admin\.env -p edunexus-platform -f super-admin\deployment\docker-compose.yml exec -T control-plane flask db upgrade
   docker compose --env-file super-admin\.env -p edunexus-platform -f super-admin\deployment\docker-compose.yml exec control-plane flask bootstrap-super-manager
   ```

   Bootstrap interactively prompts for the initial owner's email, name, and
   password. Deliver the displayed TOTP enrollment URI and recovery codes
   securely; neither is displayed again.
4. Verify readiness at `http://127.0.0.1:5100/health/ready`. Put a TLS reverse
   proxy in front of this loopback-bound development endpoint before remote
   access. See [installation](docs/INSTALLATION.md) and
   [security](docs/SECURITY.md).

Do not use the example placeholder values or test keys for production. The
separate platform stack has its own named volumes and Compose project name.

## Development and tests

From `super-admin/backend` with the project dependencies installed:

```powershell
python -m unittest tests.test_control_plane -v
node --check ..\..\super-admin\frontend\assets\js\app.js
```

For local development, set the required platform configuration in the
environment, including an explicit PostgreSQL `SUPER_ADMIN_DATABASE_URL` and
external signing key paths, before running Flask. The app checks PostgreSQL
connectivity at startup. Use Alembic migrations; do not use `db.create_all()`
for deployments.

See the [architecture](docs/ARCHITECTURE.md), [admin guide](docs/ADMIN_GUIDE.md),
[API reference](docs/API_REFERENCE.md), and [update system](docs/UPDATE_SYSTEM.md).
