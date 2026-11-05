# EduNexus Magic Patterns Migration

## Source and target

- Source design system: `MP/`
- Target application: `frontend/`
- Backend: `backend/`

The original application continues to run from the static HTML/CSS/JS frontend in `frontend/`, while the reusable design language and component patterns from `MP/` were adapted into the shared theme and shell styles that power the dashboards.

## Existing architecture

- Frontend: vanilla HTML, CSS, and JavaScript served by Flask from `backend/`
- Backend: Flask API with role-based routes and MongoDB-oriented business logic
- Auth model: login via `/login`-style flows and role-aware dashboard redirection
- Dashboards: manager, admin, teacher, student, and librarian

## Design system integration

The global shell, cards, navigation, chips, and theme tokens were updated to use a single enterprise SaaS palette inspired by the design-language work in `MP/`:

- Deep indigo primary accent
- Violet highlight surfaces
- Teal accent for informational actions
- Emerald success states
- Amber and rose for warnings and critical actions
- Soft neutral surfaces for charts and cards

This keeps the original backend contracts and route architecture intact while modernizing the app shell and login experience.

## Files touched

- `frontend/assets/css/admin/theme.css`
- `frontend/assets/css/login css/login.css`

## Guidance

- Keep `MP/` intact as a design-system reference and component showcase.
- Do not replace the real app with a React showcase.
- Continue using existing backend APIs and route flow for all dashboards.
- Prefer shared design tokens over page-specific color overrides.

## How to run

```powershell
cd .
py backend\init_database.py
cd backend
py app.py
```

Then open `http://localhost:5000/`.
