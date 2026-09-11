import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from flask import jsonify

with patch.dict(os.environ, {"FLASK_ENV": "testing"}):
    from app import create_app

from extensions import bcrypt, db
from database.initialization import initialize_postgres, seed_platform_records
from middleware.auth_middleware import role_required
from models.relational import BackupRecord, Permission, Role, SubscriptionPlan, User
from services.postgres_backup import create_postgres_backup, restore_postgres_backup


class RelationalAuthTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, {"FLASK_ENV": "testing"}):
            self.app = create_app(
                {
                    "TESTING": True,
                    "DATABASE_BACKEND": "postgres",
                    "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                    "JWT_SECRET_KEY": "relational-auth-test-secret",
                }
            )
        self.app.add_url_rule(
            "/test/teacher",
            view_func=role_required("Teacher")(
                lambda: (jsonify({"status": "ok"}), 200)
            ),
        )
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.client = self.app.test_client()
        self.email = "student@example.test"
        self.password = "correct-horse-battery"
        response = self.client.post(
            "/auth/register",
            json={
                "full_name": "Test Student",
                "email": self.email,
                "password": self.password,
            },
        )
        self.assertEqual(response.status_code, 201, response.get_json())

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def _login(self, password=None):
        return self.client.post(
            "/auth/login",
            json={"email": self.email, "password": password or self.password},
        )

    def test_login_profile_logout_and_session_revocation(self):
        login = self._login()
        self.assertEqual(login.status_code, 200, login.get_json())
        payload = login.get_json()
        self.assertEqual(payload["user"]["role"], "Student")
        access_token = payload["access_token"]
        headers = {"Authorization": f"Bearer {access_token}"}

        profile = self.client.get("/auth/me", headers=headers)
        self.assertEqual(profile.status_code, 200, profile.get_json())
        self.assertEqual(profile.get_json()["email"], self.email)

        logout = self.client.post("/auth/logout", headers=headers)
        self.assertEqual(logout.status_code, 200, logout.get_json())
        revoked_profile = self.client.get("/auth/me", headers=headers)
        self.assertEqual(revoked_profile.status_code, 401)

    def test_refresh_rotates_and_rejects_reuse(self):
        login = self._login()
        refresh_token = login.get_json()["refresh_token"]
        response = self.client.post(
            "/auth/refresh",
            headers={"Authorization": f"Bearer {refresh_token}"},
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertNotEqual(response.get_json()["refresh_token"], refresh_token)

        reused = self.client.post(
            "/auth/refresh",
            headers={"Authorization": f"Bearer {refresh_token}"},
        )
        self.assertEqual(reused.status_code, 401)

    def test_password_change_revokes_sessions_and_updates_credentials(self):
        login = self._login()
        access_token = login.get_json()["access_token"]
        response = self.client.post(
            "/auth/change-password",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "current_password": self.password,
                "new_password": "a-different-long-password",
            },
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(self._login().status_code, 401)
        self.assertEqual(
            self._login("a-different-long-password").status_code,
            200,
        )

    def test_role_decorator_uses_relational_user_role(self):
        login = self._login()
        headers = {
            "Authorization": f"Bearer {login.get_json()['access_token']}"
        }
        response = self.client.get("/test/teacher", headers=headers)
        self.assertEqual(response.status_code, 403)

    def test_login_rejects_invalid_password(self):
        response = self._login("not-the-password")
        self.assertEqual(response.status_code, 401)

    def test_expired_access_token_is_rejected(self):
        self.app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(seconds=-1)
        login = self._login()
        self.assertEqual(login.status_code, 200, login.get_json())
        response = self.client.get(
            "/auth/me",
            headers={
                "Authorization": f"Bearer {login.get_json()['access_token']}"
            },
        )
        self.assertEqual(response.status_code, 401)

    def test_platform_seed_is_idempotent_and_preserves_existing_values(self):
        seed_platform_records()
        Role.query.filter_by(code="Manager", organization_id=None).one().name = (
            "Preserve this customized role name"
        )
        db.session.commit()
        initial_counts = (
            Role.query.count(),
            Permission.query.count(),
            SubscriptionPlan.query.count(),
        )

        seed_platform_records()

        self.assertEqual(
            (
                Role.query.count(),
                Permission.query.count(),
                SubscriptionPlan.query.count(),
            ),
            initial_counts,
        )
        self.assertEqual(
            Role.query.filter_by(code="Manager", organization_id=None).one().name,
            "Preserve this customized role name",
        )

    def test_postgres_initializer_refuses_non_postgres_databases(self):
        with self.assertRaisesRegex(RuntimeError, "requires a PostgreSQL connection"):
            initialize_postgres(self.app)

    def test_application_refuses_sqlite_for_non_testing_postgres_mode(self):
        with patch.dict(os.environ, {"FLASK_ENV": "development"}):
            with self.assertRaisesRegex(RuntimeError, "SQLite is not an integration"):
                create_app(
                    {
                        "DATABASE_BACKEND": "postgres",
                        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                    }
                )

    def test_restore_refuses_to_target_the_active_database(self):
        database_url = "postgresql+psycopg://user:pass@db.example.test:5432/edunexus"
        self.app.config["SQLALCHEMY_DATABASE_URI"] = database_url
        with self.assertRaisesRegex(ValueError, "must not be the active"):
            restore_postgres_backup("not-used.dump", database_url)

    def test_backup_is_marked_complete_only_after_file_validation(self):
        self.app.config.update(
            DATABASE_BACKEND="postgres",
            SQLALCHEMY_DATABASE_URI=(
                "postgresql+psycopg://user:pass@db.example.test:5432/edunexus"
            ),
        )
        with tempfile.TemporaryDirectory() as directory:
            self.app.config["POSTGRES_BACKUP_DIRECTORY"] = directory

            def fake_run(args, **_kwargs):
                if args[0] == "pg_dump":
                    Path(args[args.index("--file") + 1]).write_bytes(b"test dump")
                return SimpleNamespace(returncode=0, stderr="")

            with patch(
                "services.postgres_backup._tool",
                side_effect=lambda name: name,
            ), patch("services.postgres_backup.subprocess.run", side_effect=fake_run):
                record = create_postgres_backup()

            self.assertEqual(record.status, "completed")
            self.assertEqual(record.size_bytes, len(b"test dump"))
            self.assertTrue(Path(record.file_path).is_file())

    def test_backup_failure_is_recorded_and_not_reported_as_success(self):
        self.app.config.update(
            DATABASE_BACKEND="postgres",
            SQLALCHEMY_DATABASE_URI=(
                "postgresql+psycopg://user:pass@db.example.test:5432/edunexus"
            ),
        )
        with tempfile.TemporaryDirectory() as directory:
            self.app.config["POSTGRES_BACKUP_DIRECTORY"] = directory
            with patch(
                "services.postgres_backup._tool",
                side_effect=RuntimeError("pg_dump is missing"),
            ):
                with self.assertRaisesRegex(RuntimeError, "pg_dump is missing"):
                    create_postgres_backup()

            record = BackupRecord.query.order_by(BackupRecord.created_at.desc()).first()
            self.assertEqual(record.status, "failed")
            self.assertIn("pg_dump is missing", record.error_message)

    def test_public_system_settings_use_relational_defaults(self):
        response = self.client.get("/settings")
        self.assertEqual(response.status_code, 200, response.get_json())
        settings = response.get_json()["settings"]
        self.assertEqual(settings["system_name"], "EduNexus")
        self.assertEqual(settings["system_logo"], "/assets/images/logo.png")
        self.assertIsNotNone(settings["updated_at"])
        self.assertEqual(
            self.client.get("/settings").status_code,
            200,
        )

    def test_manager_backup_routes_use_postgres_history_and_configuration(self):
        user = User.query.filter_by(email=self.email).one()
        user.role = "Manager"
        db.session.commit()
        login = self._login()
        headers = {
            "Authorization": f"Bearer {login.get_json()['access_token']}"
        }

        config_response = self.client.get(
            "/manager/backup/config",
            headers=headers,
        )
        self.assertEqual(config_response.status_code, 200)
        self.assertEqual(config_response.get_json()["backend"], "postgres")
        self.assertFalse(config_response.get_json()["restore_enabled"])

        history_response = self.client.get(
            "/manager/backup/history",
            headers=headers,
        )
        self.assertEqual(history_response.status_code, 200)
        self.assertEqual(history_response.get_json()["backups"], [])

    def test_all_five_existing_roles_can_authenticate(self):
        roles = ("Manager", "Admin", "Teacher", "Librarian")
        role_password = "role-test-password"
        password_hash = bcrypt.generate_password_hash(role_password)
        if isinstance(password_hash, bytes):
            password_hash = password_hash.decode("utf-8")
        db.session.add_all(
            [
                User(
                    public_id=f"{role.upper()}-TEST",
                    email=f"{role.lower()}@example.test",
                    password_hash=password_hash,
                    full_name=f"Test {role}",
                    role=role,
                    is_active=True,
                )
                for role in roles
            ]
        )
        db.session.commit()

        for role in (*roles, "Student"):
            email = (
                self.email
                if role == "Student"
                else f"{role.lower()}@example.test"
            )
            response = self.client.post(
                "/auth/login",
                json={"email": email, "password": role_password if role != "Student" else self.password},
            )
            self.assertEqual(response.status_code, 200, response.get_json())
            self.assertEqual(response.get_json()["user"]["role"], role)


if __name__ == "__main__":
    unittest.main()
