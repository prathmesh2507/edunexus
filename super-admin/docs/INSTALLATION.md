# Installation

## Prerequisites

- Docker Engine/Desktop and Docker Compose.
- A private `.env` copied from `super-admin/.env.example`.
- Three externally stored Ed25519 key pairs: license documents, release
  manifests, and first-Manager invitations.
- A unique Fernet key for MFA secret encryption.
- SMTP credentials with TLS or SSL enabled for invitation email.
- Persistent storage for the platform PostgreSQL data and release artifacts.

## Configure and start

Replace all example values. Use separately generated random strings for
`SUPER_ADMIN_SECRET_KEY`, `SUPER_ADMIN_JWT_SECRET_KEY`, and
`PLATFORM_POSTGRES_PASSWORD`. Ensure `SUPER_ADMIN_DATABASE_URL` uses the
`platform-postgres` Compose host and the same password with URL encoding
applied to its password component. The Super Admin database credentials must
not match an institution's credentials. Use an alphanumeric random value for
`PLATFORM_REDIS_PASSWORD` so it can be safely embedded in the private Redis
URL. Generate the MFA key with Python:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Keep all six Ed25519 key files in `C:\secure\platform`; do not generate or
store production signing keys in this repository. The invitation key must be
dedicated to Manager invitations and must not reuse the licensing or release
key. Configure SMTP using the private `.env`; Compose does not print the
invitation link or signing material in its response. The `.env` variables
must point to these host paths. Set `CONTROL_PLANE_PUBLIC_URL` to the HTTPS
public URL and `TRUSTED_HOSTS` to the exact public hostname plus
`localhost,127.0.0.1` for container health checks.

| Backend environment variable | Host file | Read-only container path |
| --- | --- | --- |
| `LICENSE_SIGNING_PRIVATE_KEY_FILE` | `C:\secure\platform\license-ed25519-private.pem` | `/run/secrets/license-ed25519-private.pem` |
| `LICENSE_SIGNING_PUBLIC_KEY_FILE` | `C:\secure\platform\license-ed25519-public.pem` | `/run/secrets/license-ed25519-public.pem` |
| `RELEASE_SIGNING_PRIVATE_KEY_FILE` | `C:\secure\platform\release-ed25519-private.pem` | `/run/secrets/release-ed25519-private.pem` |
| `RELEASE_SIGNING_PUBLIC_KEY_FILE` | `C:\secure\platform\release-ed25519-public.pem` | `/run/secrets/release-ed25519-public.pem` |
| `MANAGER_INVITATION_SIGNING_PRIVATE_KEY_FILE` | `C:\secure\platform\manager-invitation-ed25519-private.pem` | `/run/secrets/manager-invitation-ed25519-private.pem` |
| `MANAGER_INVITATION_SIGNING_PUBLIC_KEY_FILE` | `C:\secure\platform\manager-invitation-ed25519-public.pem` | `/run/secrets/manager-invitation-ed25519-public.pem` |

Compose uses the `.env` values as host-side bind sources and sets the same
environment variables inside the container to the listed container paths.
The backend validates that each public key matches its corresponding private
key at startup. All six bind mounts are read-only; the Docker build excludes
`.pem` and `.key` files.

Then run from the repository root:

```powershell
docker compose --env-file super-admin\.env -p edunexus-platform -f super-admin\deployment\docker-compose.yml config --quiet
docker compose --env-file super-admin\.env -p edunexus-platform -f super-admin\deployment\docker-compose.yml up --build -d
docker compose --env-file super-admin\.env -p edunexus-platform -f super-admin\deployment\docker-compose.yml exec -T control-plane flask db upgrade
docker compose --env-file super-admin\.env -p edunexus-platform -f super-admin\deployment\docker-compose.yml exec control-plane flask bootstrap-super-manager
```

Bootstrap is allowed only when the platform user table is empty. It prompts
for an owner identity and password, then displays the TOTP URI and one-time
recovery codes. Store the recovery codes securely and enroll the TOTP secret
immediately.

Check `http://127.0.0.1:5100/health/ready`. Production access requires a TLS
reverse proxy, firewall policy, PostgreSQL volume backups, and monitored
service health. `docker compose -p edunexus-platform -f super-admin\deployment\docker-compose.yml down` stops the services without deleting
volumes. Do not use `down -v` on a deployment with data.

## Upgrade

Back up the platform database and artifact volume first. Pull/build the
reviewed release, then run `flask db upgrade` through the Compose service and
restart it. The platform stack is separate from all institutional Compose
projects and volumes.
