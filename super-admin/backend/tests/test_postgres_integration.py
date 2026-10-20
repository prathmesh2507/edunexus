"""Opt-in integration tests for an explicitly disposable platform PostgreSQL DB."""

import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from cryptography.fernet import Fernet
from sqlalchemy import inspect, select, text
from sqlalchemy.engine import make_url


RUN_POSTGRES_TESTS = os.environ.get("RUN_SUPER_ADMIN_POSTGRES_INTEGRATION_TESTS") == "1"
POSTGRES_TEST_URL = os.environ.get("SUPER_ADMIN_TEST_DATABASE_URL")

if RUN_POSTGRES_TESTS:
    if not POSTGRES_TEST_URL:
        raise RuntimeError(
            "RUN_SUPER_ADMIN_POSTGRES_INTEGRATION_TESTS=1 requires "
            "SUPER_ADMIN_TEST_DATABASE_URL."
        )
    test_url = make_url(POSTGRES_TEST_URL)
    if test_url.get_backend_name() != "postgresql":
        raise RuntimeError("The Super Admin integration suite requires PostgreSQL.")
    if not test_url.database or "test" not in test_url.database.lower():
        raise RuntimeError(
            "SUPER_ADMIN_TEST_DATABASE_URL must name a disposable database "
            "containing 'test'."
        )

with patch.dict(
    os.environ,
    {"FLASK_ENV": "testing", "SUPER_ADMIN_DATABASE_URL": "sqlite://"},
):
    from app import create_app
    from extensions import bcrypt, db
    from models import PlatformAuditLog, PlatformSession, PlatformUser
    from security.auth import encrypt_mfa_secret, totp


@unittest.skipUnless(
    RUN_POSTGRES_TESTS,
    "Set RUN_SUPER_ADMIN_POSTGRES_INTEGRATION_TESTS=1 and "
    "SUPER_ADMIN_TEST_DATABASE_URL to run real PostgreSQL tests.",
)
class SuperAdminPostgreSQLIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mfa_secret = Fernet.generate_key().decode("ascii")
        cls.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "phase-two-test-platform-secret-0123456789",
            "JWT_SECRET_KEY": "phase-two-test-platform-jwt-0123456789",
            "SQLALCHEMY_DATABASE_URI": POSTGRES_TEST_URL,
            "SQLALCHEMY_ENGINE_OPTIONS": {
                "pool_pre_ping": True,
                "pool_size": 2,
                "max_overflow": 0,
            },
            "PLATFORM_MFA_ENCRYPTION_KEY": cls.mfa_secret,
            "RATELIMIT_ENABLED": False,
            "TELEMETRY_ENABLED": False,
        })
        cls.app_context = cls.app.app_context()
        cls.app_context.push()
        if db.engine.dialect.name != "postgresql":
            raise RuntimeError("Super Admin tests must connect to PostgreSQL.")
        with db.engine.connect() as connection:
            if connection.execute(
                text("SELECT to_regclass('public.alembic_version')")
            ).scalar_one() is None:
                raise RuntimeError(
                    "Super Admin migrations must be applied before integration tests."
                )

    @classmethod
    def tearDownClass(cls):
        db.session.remove()
        db.engine.dispose()
        cls.app_context.pop()

    def test_platform_schema_health_auth_and_crud(self):
        client = self.app.test_client()
        readiness = client.get("/health/ready")
        self.assertEqual(readiness.status_code, 200, readiness.get_json())
        self.assertEqual(
            readiness.get_json()["database"],
            "platform-postgresql",
        )

        tables = set(inspect(db.engine).get_table_names())
        self.assertIn("platform_users", tables)
        self.assertIn("platform_sessions", tables)
        self.assertIn("platform_audit_logs", tables)
        self.assertNotIn("users", tables)
        self.assertNotIn("attendance_records", tables)

        marker = uuid4().hex
        user = PlatformUser(
            email=f"phase2-{marker}@example.invalid",
            full_name="PostgreSQL Integration Owner",
            password_hash=bcrypt.generate_password_hash(
                "phase-two-platform-integration-password"
            ).decode("utf-8"),
            role="SUPER_MANAGER",
            mfa_secret_encrypted=encrypt_mfa_secret("JBSWY3DPEHPK3PXP"),
            recovery_code_hashes=[],
        )
        db.session.add(user)
        db.session.commit()
        user_id = user.id

        try:
            persisted = db.session.scalar(
                select(PlatformUser).where(PlatformUser.id == user_id)
            )
            self.assertEqual(persisted.email, f"phase2-{marker}@example.invalid")

            login = client.post(
                "/api/v1/auth/login",
                json={
                    "email": persisted.email,
                    "password": "phase-two-platform-integration-password",
                    "totp_code": totp("JBSWY3DPEHPK3PXP"),
                },
            )
            self.assertEqual(login.status_code, 200, login.get_json())
            session = db.session.scalar(
                select(PlatformSession).where(
                    PlatformSession.user_id == user_id
                )
            )
            self.assertIsNotNone(session)
            self.assertTrue(
                db.session.scalar(
                    select(PlatformAuditLog.id).where(
                        PlatformAuditLog.resource_id == str(user_id),
                        PlatformAuditLog.action == "auth.login",
                    )
                )
            )
        finally:
            db.session.query(PlatformSession).filter_by(user_id=user_id).delete()
            db.session.query(PlatformAuditLog).filter_by(
                resource_id=str(user_id)
            ).delete()
            db.session.delete(db.session.get(PlatformUser, user_id))
            db.session.commit()
