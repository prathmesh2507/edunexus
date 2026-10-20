# EduNexus

EduNexus is a self-hosted institutional management platform with a Flask API
and vanilla HTML, CSS, and JavaScript frontend. PostgreSQL is the only supported
production database. MongoDB is available only through the isolated optional
legacy export utility; the application does not connect to MongoDB.
Flask serves the frontend directly, with no separate frontend build.

## Requirements

- Python 3.9 or newer
- PostgreSQL 16 for normal development and production
- Node.js (only needed for JavaScript syntax checks)

## Local setup (Windows PowerShell)

From the repository root:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r backend\requirements.txt
Copy-Item .env.example backend\.env
```

Edit `backend\.env` and set unique `SECRET_KEY` and `JWT_SECRET_KEY` values.
Set `DATABASE_URL` to a PostgreSQL connection string (URL-encode special
characters in its password). Then upgrade the database and start Flask:

```powershell
Set-Location backend
py -m flask --app app db upgrade
py app.py
```

Open `http://localhost:5000/`. The API and frontend are served from the same
origin. The application loads `backend\.env` automatically. Do not use the
development key defaults in a deployed environment; production startup requires
`SECRET_KEY`, `JWT_SECRET_KEY`, `DATABASE_URL`, Redis-backed rate limiting,
explicit `TRUSTED_HOSTS`, an HTTPS `APP_URL`, and a valid
`BACKUP_ENCRYPTION_KEY`.

`init_database.py` applies the configured Alembic migrations and inserts only
missing reference records. It does not create sample or placeholder records.

## Roles and workflows

- **Manager** — institution departments, role/user analytics, logs, database
  backup and restore, and scheduled backups.
- **Admin** — department students, courses and teacher assignments, academic
  periods, messages, profile requests, reports, and promotions.
- **Teacher** — assigned courses and students, attendance, marks, course
  materials, announcements, and student messaging.
- **Student** — profile and update requests, course materials, attendance,
  performance, reports, announcements, and messages.
- **Librarian** — book catalog, issue/return, overdue items, fines, and reports.

Role dashboards are available at `/manager/index.html`, `/admin/index.html`,
`/teacher/index.html`, `/student/index.html`, and `/librarian/index.html`.
Public self-registration and direct first-account setup are disabled. The
signed invitation flow provisions the initial Manager. Manager-only API
authorization now covers Admin, Teacher, Student, and Librarian provisioning;
account activation/password-reset flows and bulk student import remain
incomplete.

## Configuration

Important environment variables (see [`.env.example`](./.env.example)):

- `FLASK_ENV`: `development`, `testing`, or `production`
- `SECRET_KEY`, `JWT_SECRET_KEY`: separate Flask and JWT signing secrets
- `DATABASE_URL`: required PostgreSQL connection string
- `CORS_ORIGINS`: comma-separated allowed origins
- `REDIS_URL`: shared rate-limit storage; production Compose provides an
  internal Redis service, while `memory://` is for local development only
- `AUTO_BACKUP_ENABLED`: enables a daily UTC backup at midnight on startup

Manager-configured backup schedules use UTC. PostgreSQL and uploaded-file
backups can contain private student and account data. Configure
`BACKUP_ENCRYPTION_KEY`, store backups securely, and restrict access.

The institutional application uses PostgreSQL at runtime; MongoDB dependencies
are isolated to the optional legacy export utility. Production acceptance is
not complete.
See
[`backend/DATABASE_SETUP.md`](./backend/DATABASE_SETUP.md) for current database
status.

## Validation

From the repository root, the following checks do not modify application data:

```powershell
Get-ChildItem frontend\assets\js -Recurse -Filter *.js | ForEach-Object { node --check $_.FullName }
py -m compileall -q backend
git diff --check
```

For PostgreSQL integration tests, explicitly set `RUN_POSTGRES_INTEGRATION_TESTS=1`
and point `TEST_DATABASE_URL` at a disposable database whose name contains
`test`. Do not run tests against a production or unknown database.
