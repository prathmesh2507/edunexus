# Render Architecture

## Resources

The staging Blueprint creates six isolated resource categories:

1. Institutional Docker web service.
2. Super Admin Docker web service.
3. Institutional PostgreSQL 16 database.
4. Platform PostgreSQL 16 database.
5. Institutional Render Key Value instance.
6. Platform Render Key Value instance.

The Blueprint also declares separate staging disks mounted at `/data` for the two web services.

## Isolation

- Database URLs are independently referenced from separate Blueprint database names.
- Redis URLs are independently referenced from separate Key Value names.
- JWT, Flask, MFA and backup keys are not shared.
- Ed25519 private keys are not stored in `render.yaml`.
- Institutional operations do not require Super Admin availability.

## Networking

Database and Key Value private connection URLs should be used. Public IP allowlists are not required for private service-to-resource connectivity.
