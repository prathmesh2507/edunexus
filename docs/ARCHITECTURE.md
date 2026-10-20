# Architecture

EduNexus is a single-origin Flask application. Flask serves `frontend/`, and
the role APIs use `/auth`, `/manager`, `/admin`, `/teacher`, `/student`,
`/librarian`, `/settings`, `/setup`, and `/platform`.

Each institution deployment owns its PostgreSQL database, upload volume,
backup volume and license file. The optional control plane stores no academic
records and is disabled unless a platform API key is configured.
