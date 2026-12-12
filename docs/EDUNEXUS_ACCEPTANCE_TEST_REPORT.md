# EduNexus Acceptance Test Report

## Executed test commands

## Authentication root cause

The valid-login browser failure was not an application authentication defect:

- The browser test base URL originally targeted port `5000`.
- Port `5000` was served by an existing Gunicorn/application process and database.
- The disposable test accounts and PostgreSQL database were attached to a separate process/database.
- Direct valid-login probes against a dedicated disposable Flask process on port `5510` succeeded for Admin and Student.
- Manager login correctly required the valid disposable TOTP code.
- The prior browser tests were therefore targeting a stale/wrong service/database rather than the test fixture.

No authentication control was weakened or bypassed to resolve the issue.

### Institutional offline suite

```powershell
Set-Location backend
python -m unittest discover -s tests -p "test_*.py" -v
```

Result: 51 tests discovered, 40 passed and 11 PostgreSQL opt-in tests skipped in the offline configuration.

### Institutional live PostgreSQL suite

```powershell
docker run --rm --network bridge `
  -e RUN_POSTGRES_INTEGRATION_TESTS=1 `
  -e TEST_DATABASE_URL="<disposable PostgreSQL URL>" `
  edunexus-institution-final:latest `
  python -m unittest discover -s tests -p "test_*.py" -v
```

Result: 51/51 passed in the official institutional image against PostgreSQL 16.

### Super Admin live suite

```powershell
Set-Location super-admin\backend
$env:RUN_SUPER_ADMIN_POSTGRES_INTEGRATION_TESTS="1"
$env:SUPER_ADMIN_TEST_DATABASE_URL="<disposable Super Admin PostgreSQL URL>"
python -m unittest discover -s tests -p "test_*.py" -v
```

Result: 12/12 passed against a fresh disposable PostgreSQL database.

### Browser suite

```powershell
npm install
npx playwright install chromium
npm run test:e2e
```

Result: 20/20 passed.

Verified:

- Invalid login feedback
- Mobile login layout
- Manager, Admin, Teacher, Student and Librarian dashboard routes reject unauthenticated access
- Valid Manager, Admin, Teacher, Student and Librarian browser login journeys
- Manager MFA browser acceptance
- Logout and post-logout session rejection for institutional roles
- All five Super Admin platform-role browser login journeys
- Super Manager institution creation in the browser
- Operations Manager platform-user denial
- Super Admin invalid-login rejection

Browser work still not verified:

- Cross-role mutations
- Full forms, uploads and responsive navigation

### Docker

Both source builds passed:

```powershell
docker build -t edunexus-institution-final:latest -f backend/Dockerfile .
docker build -t edunexus-super-final:latest -f super-admin/backend/Dockerfile super-admin
```

## Skipped tests

- Institutional offline run: 11 PostgreSQL opt-in tests skipped.
- Super Admin offline run: 1 PostgreSQL opt-in test skipped.

## Failure scenarios

Verified in offline/live suites:

- Invalid credentials
- Revoked sessions
- Expired account tokens
- MFA lockout/recovery behavior
- Invitation replay and mismatch
- Cross-tenant enrollment constraints
- Overpayment and concurrent duplicate finance requests
- Invalid and modified licenses
- Backup tool major-version mismatch
- Active database and active upload restore rejection

Not live-verified:

- SMTP delivery failure
- Redis outage
- Database outage
- Real cross-institution browser penetration
- Public custom-domain routing

