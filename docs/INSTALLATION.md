# Installation

## Docker

```powershell
Copy-Item deployment\.env.example backend\.env
# Edit backend/.env and set strong secrets and passwords.
docker compose up -d --build
docker compose ps
docker compose logs -f web
```

Open `http://127.0.0.1:5000/setup/status`, then use the setup API or UI to
create the institution and first administrator. Use `docker compose exec postgres psql`
for database administration only if needed.

## External PostgreSQL

Set `DATABASE_URL` to the institution-owned PostgreSQL server. Do not expose
the PostgreSQL port publicly. Set `DATABASE_BACKEND=postgres`.
