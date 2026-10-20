# Institutional Database Setup

## Database boundary

The institutional application uses PostgreSQL through SQLAlchemy and Alembic.
Each institution is deployed with its own PostgreSQL database and credentials.
The Super Admin control plane uses a separate application and database.
Institutional runtime startup, authentication middleware, routes, models, and
configuration do not initialize or query MongoDB.

The optional `utils/mongo_to_postgres.py` tool is isolated from application
startup and currently exports selected legacy MongoDB collections to JSON. It
does **not** import or convert those records into relational tables, so it is
not a completed data migration.

## Configure and migrate

Set `DATABASE_URL` to the institution's PostgreSQL connection. Use a URL-encoded
password when it contains reserved URL characters. Production also requires
separate `SECRET_KEY` and `JWT_SECRET_KEY` values, a Redis `REDIS_URL`, and a
valid Fernet `BACKUP_ENCRYPTION_KEY`.

For Docker, follow [the deployment guide](../deployment/README.md). To apply
migrations in an existing configured environment:

```powershell
flask --app app db upgrade
flask --app app db current
```

`python init_database.py` checks the configured PostgreSQL connection, applies
Alembic revisions, and inserts only missing system reference records. It does
not create sample academic records or alter existing database rows. Generate
and review a new forward-only Alembic revision for model changes; do not edit
revisions that may already have been applied.

## PostgreSQL integration tests

Use a disposable PostgreSQL database whose name contains `test`. Never use an
active institutional or production database:

```powershell
$env:RUN_POSTGRES_INTEGRATION_TESTS = "1"
$env:TEST_DATABASE_URL = "postgresql+psycopg://test_user:test_password@localhost:5432/edunexus_test"
python -m pytest tests\test_postgres_integration.py -q
```

SQLite is used only for fast unit tests and is not evidence of PostgreSQL
compatibility. The opt-in suite requires real PostgreSQL and external client
utilities matching the server's PostgreSQL major version where backup tests
exercise `pg_dump` and `pg_restore`.

## Backups and restoration

The Manager backup endpoints support a PostgreSQL custom-format dump and a
local uploaded-files archive. Configure `POSTGRES_BACKUP_DIRECTORY` on
persistent storage and set `BACKUP_ENCRYPTION_KEY`; production startup rejects
missing or malformed encryption keys. Backups use Fernet authenticated
encryption when the key is configured. Keep the key outside the repository and
store it separately from the backup files.

Database restoration is disabled unless `DATABASE_RESTORE_URL` targets a
separate staging database. The restore helper refuses to restore into the
active application database. The Manager `/manager/restore-files` endpoint
restores an uploaded-file archive only into a fresh `FILE_RESTORE_DIRECTORY`
outside the active upload directory; the service validates archive paths and
refuses an existing target. Object-storage backup/restore and database/file
reference reconciliation remain unimplemented, so do not treat these separate
restore operations as a complete coordinated recovery workflow.

## Optional legacy export

Install the extra dependency only in a dedicated migration environment:

```powershell
python -m pip install -r requirements-legacy-import.txt
python utils\mongo_to_postgres.py --mongo-uri "$env:MONGO_URI" --database edunexus --output migration-export --dry-run
```

The dry run reports source counts. Omitting `--dry-run` exports source
documents as JSON without modifying the source. It does not import data,
resolve relationship mappings, or establish that any institutional records
have been migrated. Preserve a verified source backup and plan rollback before
any future import.
