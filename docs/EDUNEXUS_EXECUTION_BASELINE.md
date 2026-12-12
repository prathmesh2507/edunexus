# EduNexus Execution Baseline

## Repository state

- Branch: `main`
- Existing worktree changes are implementation work that must be preserved.
- No commit or push was performed.
- Institutional migration head: `b6e4f1a9c203`
- Super Admin migration head: `d2c8e4a71035`

## Architecture

- Institutional application: Flask, SQLAlchemy, PostgreSQL, Redis, vanilla HTML/CSS/JavaScript.
- Super Admin: independent Flask application and PostgreSQL database.
- MongoDB is isolated to an optional legacy exporter.
- Institutional applications are expected to operate independently of Super Admin.

## Existing implementation

The repository contains:

- Five institutional role API areas and frontend dashboards.
- PostgreSQL/SQLAlchemy models for users, academic periods, courses, attendance, marks, resources, messages, library and finance.
- Signed Manager invitation and institutional MFA/account lifecycle support.
- Student CSV/XLSX import preview and atomic import.
- Institutional backup and staging restore workflows.
- Separate Super Admin RBAC, institution, license, deployment, release, support and platform backup models/routes.
- Finance fee structures, assignments, concessions, installments, payment history, receipts and waivers.
- Examination scheduling and publication status.
- General student request types.

## Baseline test commands

Institutional:

```powershell
Set-Location backend
python -m unittest discover -s tests -p "test_*.py" -v
```

Super Admin:

```powershell
Set-Location super-admin\backend
python -m unittest discover -s tests -p "test_*.py" -v
```

Baseline evidence from the current implementation pass:

- Institutional suite: 51 tests, 40 passed offline, 11 PostgreSQL opt-in skipped.
- Super Admin suite: 12 tests, 11 passed offline, 1 PostgreSQL opt-in skipped.
- Institutional live PostgreSQL suite: 51/51 passed in the official image.
- Super Admin live PostgreSQL suite: 12/12 passed.

## Baseline known gaps

- Browser E2E tests are not yet implemented or executed.
- Object storage and coordinated backup restoration require external verification.
- SMTP, DNS, TLS and monitoring require external credentials/infrastructure.
- Public custom-domain routing is not live-verified.
- Full route-by-route cross-institution penetration testing is incomplete.
- Super Admin platform database backup implementation exists but live restore is not yet verified.
