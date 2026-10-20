# File Storage

The storage abstraction provides local and S3-compatible implementations.
Local storage must use a persistent Docker volume; the default is
`/data/uploads`. S3-compatible storage can use Cloudflare R2 or another
private S3-compatible bucket.

Storage keys include institution, category and collision-resistant names.
Existing routes are being migrated incrementally to database-backed file
metadata. Uploads must remain private and require authenticated authorization.
