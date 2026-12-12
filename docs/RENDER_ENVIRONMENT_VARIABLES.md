# Render Environment Variables

## Institutional web service

| Variable | Source |
|---|---|
| `FLASK_ENV` | Value: `production` |
| `DATABASE_BACKEND` | Value: `postgres` |
| `DATABASE_URL` | Institutional PostgreSQL `connectionString` |
| `REDIS_URL` | Institutional Key Value `connectionString` |
| `RATELIMIT_STORAGE_URI` | Institutional Key Value `connectionString` |
| `SECRET_KEY` | Render-generated |
| `JWT_SECRET_KEY` | Render-generated |
| `INSTITUTION_MFA_ENCRYPTION_KEY` | Fernet key entered in Dashboard |
| `BACKUP_ENCRYPTION_KEY` | Fernet key entered in Dashboard |
| `MANAGER_INVITATION_SIGNING_PUBLIC_KEY_FILE` | Path to a Render secret file |
| `APP_URL` | Assigned institutional staging HTTPS URL |
| `TRUSTED_HOSTS` | Onrender host and any verified custom hosts |
| `CORS_ORIGINS` | Explicit allowed institutional origins |
| `SESSION_COOKIE_SECURE` | `true` |
| `UPLOAD_FOLDER` | `/data/uploads` |
| `BACKUP_FOLDER` | `/data/backups` |
| `POSTGRES_BACKUP_DIRECTORY` | `/data/backups` |
| `STORAGE_PROVIDER` | `local` or `s3` |
| `S3_BUCKET`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_REGION` | Required only for S3 |
| `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_DEFAULT_SENDER` | SMTP provider values |

## Super Admin web service

| Variable | Source |
|---|---|
| `FLASK_ENV` | Value: `production` |
| `SUPER_ADMIN_DATABASE_URL` | Platform PostgreSQL `connectionString` |
| `REDIS_URL` | Platform Key Value `connectionString` |
| `SUPER_ADMIN_SECRET_KEY` | Render-generated |
| `SUPER_ADMIN_JWT_SECRET_KEY` | Render-generated |
| `PLATFORM_MFA_ENCRYPTION_KEY` | Fernet key entered in Dashboard |
| `PLATFORM_BACKUP_ENCRYPTION_KEY` | Fernet key entered in Dashboard |
| `LICENSE_SIGNING_PRIVATE_KEY_FILE` | Render secret-file path |
| `LICENSE_SIGNING_PUBLIC_KEY_FILE` | Render secret-file path |
| `RELEASE_SIGNING_PRIVATE_KEY_FILE` | Render secret-file path |
| `RELEASE_SIGNING_PUBLIC_KEY_FILE` | Render secret-file path |
| `MANAGER_INVITATION_SIGNING_PRIVATE_KEY_FILE` | Render secret-file path |
| `MANAGER_INVITATION_SIGNING_PUBLIC_KEY_FILE` | Render secret-file path |
| `CONTROL_PLANE_PUBLIC_URL` | Assigned platform HTTPS URL |
| `TRUSTED_HOSTS` | Onrender host and verified custom hosts |
| `SESSION_COOKIE_SECURE` | `true` |
| `ARTIFACT_DIRECTORY` | `/data/artifacts` |
| `PLATFORM_BACKUP_DIRECTORY` | `/data/backups` |
| `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_DEFAULT_SENDER` | SMTP provider values |

Never place secret values or private key PEM contents in `render.yaml`.
