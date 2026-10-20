# Architecture

EduNexus is a single-origin Flask application. Flask serves `frontend/`, and
the role APIs use `/auth`, `/manager`, `/admin`, `/teacher`, `/student`,
`/librarian`, `/settings`, and `/setup`. The legacy institutional `/platform`
authentication API has been retired.

Each institution deployment owns its PostgreSQL database, upload volume,
backup volume and license file. The separately deployed Super Admin control
plane owns its own PostgreSQL database and identity system. It stores no
academic records and does not connect to institutional databases.
