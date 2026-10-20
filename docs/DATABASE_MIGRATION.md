# Database Migration

PostgreSQL is the standard database. MongoDB remains a compatibility source.

Create a dry-run export:

```powershell
py backend\utils\mongo_to_postgres.py --mongo-uri "$env:MONGO_URI" --database edunexus --output migration-export --dry-run
```

Remove `--dry-run` only after verifying collection counts and a database backup.
The utility exports JSON snapshots and never modifies or deletes MongoDB data.
Import and relationship validation require review against the real source schema
and must be performed on a disposable test database before production cutover.
