# API reference

Base path: `/api/v1`. Platform dashboard calls use a bearer token from
`POST /auth/login`; successful login requires password and TOTP. Protected
endpoints check the current database user, active status, server-side session,
and role permission on every request.

## Authentication and platform users

- `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`,
  `GET /auth/sessions`, `DELETE /auth/sessions/<id>`
- `GET|POST /platform-users`, `PATCH /platform-users/<id>`
- `GET|PATCH /platform-roles` (Super Manager only)
- `GET /audit-logs`, `GET|PATCH /notifications`

The CLI bootstrap creates the initial Super Manager; there is no default
credential endpoint.

## Institutions, plans, and licenses

- `GET|POST /institutions`, `GET|PATCH /institutions/<id>`
- `POST /institutions/<id>/activate|archive|restore|suspend`
- `PUT /institutions/<id>/onboarding`
- `GET|POST /plans`, `PATCH /plans/<id>`
- `GET /licenses`, `POST /licenses/issue`,
  `POST /licenses/<id>/renew|revoke`, `GET /licenses/<id>/download`

License downloads return the signed JSON document. The control plane signs;
institution applications perform their own offline signature and expiry
validation.

## Deployments, support, releases, and updates

- `GET|POST /deployments`, `GET /deployments/<id>`,
  `POST /deployments/<id>/revoke`
- `POST /deployments/heartbeat` (deployment credential and explicit telemetry
  consent required)
- `GET|POST /support/tickets`, `PATCH /support/tickets/<id>`,
  `POST /support/tickets/<id>/messages`
- `GET|POST /releases`, `POST /releases/<id>/publish`,
  `GET /releases/<id>/manifest`
- `GET|POST /updates`, `POST /updates/policies`
- Deployment-authenticated update-agent calls:
  `GET /update-agent/poll`, `POST /update-agent/jobs/<id>/approve`,
  `POST /update-agent/jobs/<id>/report`,
  `GET /update-agent/artifacts/<release-id>`

Update-agent endpoints require `X-Installation-ID` and
`X-Deployment-Token`. Artifact delivery requires a published release with an
authorized update job scoped to that deployment. Agent reports accept only
bounded status/health fields; arbitrary institution data is rejected.

All collection endpoints that use pagination accept `page` and `per_page`.
Machine-readable errors use JSON with an `error` field. Health endpoints are
`/health/live` and `/health/ready`.
