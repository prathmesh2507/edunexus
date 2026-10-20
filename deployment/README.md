# EduNexus Deployment

Copy `deployment/.env.example` to `backend/.env`, replace every secret and
start from the repository root:

```powershell
docker compose up -d --build
docker compose ps
docker compose logs -f web
```

PostgreSQL, uploads and backups use named Docker volumes. Do not use
`docker compose down -v`. Expose the application only through an HTTPS reverse
proxy. Never publish PostgreSQL's port to the internet.
