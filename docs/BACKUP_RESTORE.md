# Backup and Restore

PostgreSQL backups use `pg_dump` and are validated with `pg_restore --list`.
The backup service requires PostgreSQL client utilities matching the server's
major version to avoid producing an archive that cannot be restored by an older
server.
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

The Manager `/manager/backup?format=files` endpoint creates an encrypted
archive of local uploads. File restore uses `/manager/restore-files` and
requires `FILE_RESTORE_DIRECTORY` to name a new staging path that does not
already exist and is outside the active upload directory. The archive is
path-validated and cannot overwrite the active upload tree. S3-compatible file
backup/restore and database/file reference reconciliation are not yet supported;
do not treat these separate restore operations as a complete recovery test.

Disposable PostgreSQL integration tests have exercised database restoration
into a separate staging database and local uploaded-file restoration into a
fresh staging directory, including archive integrity and retention behavior.
These tests do not establish coordinated recovery of matching database rows
and files, and must not be used against an active production database.
