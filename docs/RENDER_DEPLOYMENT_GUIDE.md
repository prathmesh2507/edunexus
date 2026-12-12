# Render Staging Deployment Guide

## 1. Authorization

No deployment must be triggered until the repository owner authorizes a Render account and paid staging resources.

## 2. Repository setup

1. Connect the repository to Render.
2. Select branch `main`.
3. Apply the root `render.yaml`.
4. Keep automatic deploy disabled; use manual approval.

## 3. Resources

Provision through the Blueprint:

- `edunexus-institution-staging`
- `edunexus-super-admin-staging`
- `edunexus-institution-staging-db`
- `edunexus-platform-staging-db`
- `edunexus-institution-staging-redis`
- `edunexus-platform-staging-redis`

## 4. Secrets

Configure separate secrets for each web service.

Create four Fernet keys for:

- Institutional MFA
- Institutional backups
- Platform MFA
- Platform backups

Create three distinct Ed25519 key pairs for licenses, releases and Manager invitations.
Store private keys only as Render secret files. Public/institution-verification paths must be separate and never contain private key files.

## 5. URLs

After provisioning:

1. Record the institution onrender.com URL.
2. Record the control-plane onrender.com URL.
3. Set `APP_URL` to the institutional HTTPS URL.
4. Set `CONTROL_PLANE_PUBLIC_URL` to the platform HTTPS URL.
5. Set `TRUSTED_HOSTS` explicitly.

## 6. Migrations

The Blueprint pre-deploy commands are:

Institutional:

```text
flask db upgrade
```

Super Admin:

```text
flask db upgrade
```

Deployments must stop if migration fails.

## 7. Health checks

Use:

- Institutional `/health/ready`
- Super Admin `/health/ready`

The readiness checks verify PostgreSQL and Redis when Redis is configured.

## 8. SMTP and storage

Configure SMTP values for account activation, password recovery and invitations.

For persistent object storage, set `STORAGE_PROVIDER=s3` and configure all required S3 variables.

## 9. Staging verification

Verify health, migrations, frontend assets, login/MFA, role permissions, database isolation, Redis isolation and the institutional application while the control plane is stopped.
