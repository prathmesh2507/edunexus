# Update Guide

1. Create a database backup and copy/verify upload and backup volumes.
2. Pull or copy the tested application release.
3. Run `docker compose up -d --build` without `down -v`.
4. Run `docker compose exec web flask --app app db upgrade`.
5. Check `/health/ready`, login and the setup/license status.
6. Preserve existing volumes; never replace them during an update.

Rollback: redeploy the previous image/tag, then restore the database and
uploads only from a verified compatible backup. Do not roll back migrations
without a reviewed rollback procedure.
