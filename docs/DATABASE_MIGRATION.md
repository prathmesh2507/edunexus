# Legacy MongoDB export status

PostgreSQL is the only supported production database. Each institution uses its
own PostgreSQL database; the Super Admin control plane uses a separate
database. MongoDB is not a supported production runtime backend.

The optional `backend/utils/mongo_to_postgres.py` tool is currently an
**exporter**, not a MongoDB-to-PostgreSQL importer. `--dry-run` reports source
collection counts. Omitting `--dry-run` writes JSON snapshots and an export
report; it does not create PostgreSQL rows, map IDs or relationships, detect
relational conflicts, or provide resumable batches. Do not remove `--dry-run`
expecting it to migrate data.

To inspect an explicitly configured, backed-up source without writing exports:

```powershell
py backend\utils\mongo_to_postgres.py --mongo-uri "$env:MONGO_URI" --database edunexus --output migration-report --dry-run
```

No real institutional dataset was provided or migrated during the current
verification. Before any legacy migration, obtain an operator-approved backup,
implement and test the missing relational importer against a disposable
PostgreSQL database, reconcile counts and relationships, and document rollback.
The existing exporter does not modify or delete MongoDB data.
