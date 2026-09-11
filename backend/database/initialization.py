"""Safe PostgreSQL schema and platform-record initialization."""

from sqlalchemy import select, text

from extensions import db
from models.relational import (
    Permission,
    Role,
    RolePermission,
    SubscriptionPlan,
)


SYSTEM_ROLES = {
    "Manager": "Institution manager",
    "Admin": "Institution administrator",
    "Teacher": "Teacher",
    "Student": "Student",
    "Librarian": "Librarian",
}

SYSTEM_PERMISSIONS = {
    "users.read": "View institution users",
    "users.manage": "Create and manage institution users",
    "academics.read": "View academic records",
    "academics.manage": "Manage courses and academic records",
    "library.manage": "Manage library records",
    "settings.manage": "Manage institution settings",
}

ROLE_PERMISSIONS = {
    "Manager": set(SYSTEM_PERMISSIONS),
    "Admin": set(SYSTEM_PERMISSIONS),
    "Teacher": {"users.read", "academics.read", "academics.manage"},
    "Student": {"academics.read"},
    "Librarian": {"library.manage"},
}


def seed_platform_records():
    """Insert only missing global reference records; never overwrite existing data."""
    if db.engine.dialect.name == "postgresql":
        db.session.execute(
            text("SELECT pg_advisory_xact_lock(:seed_lock)"),
            {"seed_lock": 732610241},
        )

    permissions = {}
    for code, description in SYSTEM_PERMISSIONS.items():
        permission = db.session.scalars(
            select(Permission).where(Permission.code == code)
        ).first()
        if permission is None:
            permission = Permission(
                code=code,
                description=description,
                scope_type="organization",
            )
            db.session.add(permission)
        permissions[code] = permission

    roles = {}
    for code, description in SYSTEM_ROLES.items():
        role = db.session.scalars(
            select(Role).where(
                Role.organization_id.is_(None),
                Role.code == code,
            )
        ).first()
        if role is None:
            role = Role(
                organization_id=None,
                code=code,
                name=code,
                description=description,
                is_system=True,
            )
            db.session.add(role)
        roles[code] = role

    db.session.flush()
    for role_code, permission_codes in ROLE_PERMISSIONS.items():
        for permission_code in permission_codes:
            permission = permissions[permission_code]
            role = roles[role_code]
            existing = db.session.get(
                RolePermission,
                {
                    "role_id": role.id,
                    "permission_id": permission.id,
                },
            )
            if existing is None:
                db.session.add(
                    RolePermission(role_id=role.id, permission_id=permission.id)
                )

    starter_plan = db.session.scalars(
        select(SubscriptionPlan).where(SubscriptionPlan.code == "starter")
    ).first()
    if starter_plan is None:
        db.session.add(
            SubscriptionPlan(
                code="starter",
                name="Starter",
                description="Starter plan",
                limits={},
                entitlements={},
                is_active=True,
            )
        )
    db.session.commit()


def initialize_postgres(app):
    """Verify PostgreSQL, apply Alembic revisions, and seed missing reference data."""
    if not app.config.get("SQLALCHEMY_DATABASE_URI"):
        raise RuntimeError(
            "PostgreSQL initialization requires DATABASE_URL or TEST_DATABASE_URL."
        )
    with app.app_context():
        if db.engine.dialect.name != "postgresql":
            raise RuntimeError(
                "PostgreSQL initialization requires a PostgreSQL connection; "
                f"received {db.engine.dialect.name!r}."
            )
        with db.engine.connect() as connection:
            connection.execute(text("SELECT 1"))

        from flask_migrate import upgrade

        upgrade(directory=app.extensions["migrate"].directory)
        seed_platform_records()
