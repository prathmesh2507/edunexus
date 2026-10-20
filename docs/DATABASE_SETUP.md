# PostgreSQL Setup

Set `DATABASE_BACKEND=postgres` and `DATABASE_URL` to an institution-owned
PostgreSQL database. The application requires PostgreSQL for normal production
operation and refuses SQLite in non-testing PostgreSQL mode.

Apply migrations:

```powershell
Set-Location backend
py -m flask --app app db upgrade
```

Docker Compose provides PostgreSQL 16.6 with a private named volume. External
PostgreSQL deployments should use TLS and a dedicated least-privilege database
user. Never publish PostgreSQL through a public port.
