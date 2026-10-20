# EduNexus Deployment

Copy `deployment/.env.example` to `backend/.env`, replace all secrets, and make
the encoded password in `DATABASE_URL` match `POSTGRES_PASSWORD`. Set
`TRUSTED_HOSTS` to the public hostname and the local health-check hosts, use an
HTTPS `APP_URL`, and generate `BACKUP_ENCRYPTION_KEY` with
`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
Start from the repository root:

```powershell
docker compose --env-file backend\.env config --quiet
docker compose --env-file backend\.env up -d --build
docker compose --env-file backend\.env exec -T web flask db upgrade
docker compose --env-file backend\.env ps
docker compose --env-file backend\.env logs -f web
```

PostgreSQL, uploads and backups use named Docker volumes. Redis is internal to
the Compose network and provides shared rate-limit state across web workers.
Do not use
`docker compose down -v`. Expose the application only through an HTTPS reverse
proxy. Never publish PostgreSQL's port to the internet.
