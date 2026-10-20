# Backup and Restore

PostgreSQL backups use `pg_dump` and are validated with `pg_restore --list`.
Persistent Docker volumes hold database data, uploads and backup archives.

For production, run backups from a separate scheduler or backup container.
Never use `docker compose down -v`.

Before restore: verify the archive, create a safety backup, confirm an
administrator, confirm the target is a separate database, and validate record
counts and application health. The existing restore helper refuses to target
the active database URL.

Set `BACKUP_ENCRYPTION_KEY` to a valid Fernet key. PostgreSQL backups are then
stored as authenticated `.dump.enc` archives. Never set this key in source
control or reuse a production key in test environments.
