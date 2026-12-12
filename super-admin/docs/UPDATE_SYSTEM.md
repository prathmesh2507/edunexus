# Update system

The update integration is a signed pull API, not a remote updater. Platform
staff publish an artifact; the service records its SHA-256 digest and signs a
manifest with the external Ed25519 release key. An institution-side agent
authenticates using its deployment credential and polls for jobs explicitly
created for that deployment.

## Policy and approval

- **Manual:** job starts `pending_institution_approval`. The institution-side
  agent approves the job with its deployment credential before it can retrieve
  the artifact.
- **Scheduled:** requires a configured update window and a future ISO-8601
  schedule. Polling and artifact download remain unavailable before that
  scheduled time.
- **Automatic:** creates a ready job only for the selected deployment. An
  installation must still have a compatible agent to retrieve and install it.

Only the selected installation can poll, approve, report, or fetch artifacts
for its update jobs. The control plane verifies artifact digests when
delivering files and scopes access by deployment ID.

## Agent responsibilities and limitations

An agent must verify the manifest signature and digest, check release
compatibility, create and verify a local backup, perform local migrations,
install the release, health-check, safely roll back when possible, and report
the outcome. The current platform does not implement these client-side
actions, schedule a background worker, or guarantee rollback. Reports are
status metadata, not proof that an external installation actually performed
the claimed operation.
