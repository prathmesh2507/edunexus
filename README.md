# EduNexus

EduNexus is a self-hosted institutional management platform with a Flask API
and vanilla HTML, CSS, and JavaScript frontend. PostgreSQL is the production
database standard; MongoDB remains available as a compatibility/migration path.
Flask serves the frontend directly, with no separate frontend build.

## Requirements

- Python 3.9 or newer
- PostgreSQL 16 or MongoDB 4.4+ for compatibility migration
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
For PostgreSQL development set `DATABASE_BACKEND=postgres` and `DATABASE_URL`.
Then initialize/upgrade the database and start Flask:

```powershell
Set-Location backend
py -m flask --app app db upgrade
py app.py
```

Open `http://localhost:5000/`. The API and frontend are served from the same
origin. The application loads `backend\.env` automatically. Do not use the
development key defaults in a deployed environment; production startup requires
`SECRET_KEY`, `JWT_SECRET_KEY`, and `MONGO_URI`.

The optional `py backend\init_database.py --sample-data` command adds development
sample records. Only run it against a disposable development database.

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
Create staff accounts from the appropriate manager/admin workflows. Public
registration is restricted to the Student role.

## Configuration

Important environment variables (see [`.env.example`](./.env.example)):

- `FLASK_ENV`: `development`, `testing`, or `production`
- `SECRET_KEY`, `JWT_SECRET_KEY`: separate Flask and JWT signing secrets
- `MONGO_URI`: application MongoDB connection string (still required by existing
  workflows during the database migration)
- `DATABASE_URL`: PostgreSQL connection string for the new SQLAlchemy schema and
  Alembic migrations
- `TEST_MONGO_URI`: isolated database URI for test-only data
- `CORS_ORIGINS`: comma-separated allowed origins
- `REDIS_URL`: rate-limit storage (`memory://` for local development)
- `AUTO_BACKUP_ENABLED`: enables a daily UTC backup at midnight on startup

Manager-configured backup schedules use UTC. JSON backups preserve BSON types
and contain application collections, so they may include private student and
account data; store them securely. Restore replaces the backed-up collections
and invalidates active sessions. A safety snapshot is recorded before restore.

The PostgreSQL schema is being introduced in stages. The current role APIs and
database setup script still use MongoDB; configuring `DATABASE_URL` does not yet
switch those workflows to PostgreSQL. See
[`backend/DATABASE_SETUP.md`](./backend/DATABASE_SETUP.md) for current database
status.

## Validation

From the repository root, the following checks do not modify application data:

```powershell
Get-ChildItem frontend\assets\js -Recurse -Filter *.js | ForEach-Object { node --check $_.FullName }
py -m compileall -q backend
git diff --check
```

For database-backed testing, point `TEST_MONGO_URI` at a disposable database
before running tests. Do not run manual scripts against a production or unknown
database.
