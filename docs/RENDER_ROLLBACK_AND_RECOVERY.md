# Render Rollback and Recovery

## Migration limitations

Alembic migrations are forward-oriented. The new institutional and platform migrations must not be rewritten or downgraded on Render.

Before migration:

- Back up the application database.
- Verify the migration chain.
- Verify the target database URL.
- Verify staging database isolation.

## Application rollback

1. Stop further deploy attempts.
2. Roll back the service to the previous successfully deployed image.
3. Restore the previous environment variables.
4. Do not roll back the database unless a reviewed backup and staging restore plan exists.
5. Verify `/health/ready` and login behavior.

## Database recovery

1. Restore only into a separate staging database.
2. Verify Alembic revision.
3. Verify the application against the staging database.
4. Repoint only after operator approval.
5. Never restore over an active database through a normal application request.

## File recovery

- Restore institutional files only into the institutional storage target.
- Restore platform artifacts separately.
- Reconcile database file metadata with restored files.
- Verify checksums before resuming writes.

## Secret recovery

- Reissue Fernet keys only with an explicit data-recovery plan.
- Reissue Ed25519 key pairs only with an explicit trust/revocation plan.
- Rotate JWT and Flask secrets in separate deploy steps.
