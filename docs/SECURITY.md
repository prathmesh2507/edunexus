# Security

- Set distinct `SECRET_KEY` and `JWT_SECRET_KEY` values in production.
- PostgreSQL is selected explicitly with `DATABASE_BACKEND=postgres`.
- JWT access sessions are stored server-side and refresh tokens are rotated.
- Role authorization is enforced by backend decorators; frontend role checks
  are not authorization.
- Security headers are applied centrally.
- Upload providers enforce institution-specific storage keys and reject
  traversal.
- License keys use Ed25519 signatures. Never distribute or commit the private key.
- Configure HTTPS at the reverse proxy and keep database ports private.
