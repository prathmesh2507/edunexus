# Installation

## Docker

```powershell
Copy-Item deployment\.env.example backend\.env
# Set unique secrets and matching PostgreSQL credentials. URL-encode the
# password component in DATABASE_URL; use the Compose host name "postgres".
# Set TRUSTED_HOSTS to your public host plus localhost/127.0.0.1 for health
# checks. Production APP_URL must use HTTPS. Generate BACKUP_ENCRYPTION_KEY
# with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
docker compose --env-file backend\.env config --quiet
docker compose --env-file backend\.env up -d --build
docker compose --env-file backend\.env exec -T web flask db upgrade
docker compose --env-file backend\.env ps
docker compose --env-file backend\.env logs -f web
```

Open `http://127.0.0.1:5000/health/ready` and
`http://127.0.0.1:5000/setup/status`. PostgreSQL readiness is required before
the web service starts. The institutional stack owns a separate PostgreSQL
service, an internal shared Redis rate-limit service, and named volumes; never
reuse the Super Admin database or credentials. Public TLS termination remains
an operator-managed reverse-proxy responsibility and was not externally tested.
For the alternate deployment Compose file, add
`-f deployment\docker-compose.yml` to each command above.

## External PostgreSQL

Set `DATABASE_URL` to the institution-owned PostgreSQL server. Do not expose
the PostgreSQL port publicly. Production rejects SQLite and MongoDB URLs.

## First Manager onboarding

The public `/auth/register` and `/setup/initialize` account-creation paths are
disabled. The Super Admin issues a signed, single-use Manager invitation to
the configured institutional deployment URL; the invited Manager creates
their password and enrolls TOTP MFA in the invitation flow. Institutional
Compose mounts only the invitation **public** key read-only at
`/run/secrets/manager-invitation-ed25519-public.pem`. Keep the corresponding
private key only in the Super Admin deployment and never put it in an
institutional image or environment file.

Set `INSTITUTION_ID` to the registered control-plane institution UUID,
`MANAGER_INVITATION_SIGNING_PUBLIC_KEY_FILE` to that mounted container path,
and `INSTITUTION_MFA_ENCRYPTION_KEY` to a separately generated Fernet key.
Set `CONTROL_PLANE_URL` to the Super Admin base URL to check revocation and
report acceptance when online. An offline institution verifies the signed
invitation and local replay record; it cannot learn about revocations issued
after it loses contact with the control plane.

This invitation flow covers the first Manager only. Manager-only account
provisioning is enforced by the backend APIs for Admin, Teacher, Student, and
Librarian creation. Secure activation/password-reset flows and bulk student
import remain incomplete; see [the testing report](TESTING_REPORT.md) before
treating identity workflows as production complete.
