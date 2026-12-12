# Final Repository Inventory

## Baseline

- Git branch: `main`
- Tracked files before cleanup: 262
- Repository source and configuration areas were inventoried recursively.
- Existing uncommitted implementation changes were preserved.

## Institutional application

Required application files include:

- `backend/app.py`
- `backend/config.py`
- `backend/extensions.py`
- `backend/routes/*.py`
- `backend/models/*.py`
- `backend/services/*.py`
- `backend/middleware/*.py`
- `backend/migrations/versions/*.py`
- `frontend/**/*.html`
- `frontend/assets/**/*`
- `backend/Dockerfile`
- `backend/requirements.txt`

## Super Admin application

Required application files include:

- `super-admin/backend/app.py`
- `super-admin/backend/config.py`
- `super-admin/backend/extensions.py`
- `super-admin/backend/models/__init__.py`
- `super-admin/backend/security/*.py`
- `super-admin/backend/migrations/versions/*.py`
- `super-admin/frontend/**/*`
- `super-admin/backend/Dockerfile`
- `super-admin/requirements.txt`

## Required tests

- `backend/tests/test_*.py`
- `backend/test_manager_api.py`
- `super-admin/backend/tests/test_*.py`
- `tests/e2e/*.spec.js`
- `playwright.config.js`

## Generated artifacts identified and removed

- Repository `node_modules/`
- Python `__pycache__/` directories
- `backend/.pytest_cache/`
- Playwright `test-results/` and `playwright-report/`
- Tracked `backend/logs/app.log`
- Duplicate unreferenced images `frontend/assets/images/backgroun.jpg` and `frontend/assets/images/background.jpg`

## Retained intentionally

- `backend/.venv/` because it is the active local test environment.
- `backend/.env` and `super-admin/.env` because they may contain local development configuration and credentials.
- `backend/logs/` remains as a runtime logging target.
- `backend/uploads/.gitkeep` and subdirectory placeholders.
- Optional legacy MongoDB exporter and requirements.
- Historical migration files.
- Local Docker Compose files.
- Deployment and environment templates.

