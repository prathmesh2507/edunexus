import os
import base64
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from flask import jsonify
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from urllib.error import HTTPError, URLError

with patch.dict(os.environ, {"FLASK_ENV": "testing"}):
    from app import create_app

from config import _database_url, get_config
from extensions import bcrypt, db
from database.initialization import initialize_postgres, seed_platform_records
from middleware.auth_middleware import role_required
from models.relational import (
    AcademicPeriod,
    Assessment,
    AuditEvent,
    BackupRecord,
    Course,
    DirectMessage,
    Enrollment,
    FeePayment,
    FeeStructure,
    Mark,
    OrganizationalUnit,
    Permission,
    Role,
    StudentFeeAssignment,
    SubscriptionPlan,
    TeacherAssignment,
    User,
    Organization,
    ManagerInvitationAcceptance,
)
from services.auth_service import issue_tokens
from services.postgres_backup import (
    _tool,
    create_postgres_backup,
    restore_postgres_backup,
)
from services.institutional_mfa import encrypt_secret, new_recovery_codes, totp
from services.account_lifecycle import issue_account_token
from services.manager_invitation import (
    _NoRedirectHandler,
    check_central_invitation_status,
)


class RelationalAuthTests(unittest.TestCase):
    def test_production_host_header_helper_rejects_unknown_hosts(self):
        from app import host_is_allowed, normalize_host_header

        hosts = ["institution.example.test", "localhost"]
        self.assertTrue(host_is_allowed("institution.example.test", hosts))
        self.assertTrue(host_is_allowed("institution.example.test:5000", hosts))
        self.assertTrue(host_is_allowed("LOCALHOST", hosts))
        self.assertFalse(host_is_allowed("other.example.test", hosts))
        self.assertEqual(normalize_host_header("[::1]:5000"), "::1")

    def test_neon_database_url_preserves_sslmode_and_adds_it_for_external_hosts(self):
        from config import _database_url

        with patch.dict(
            os.environ,
            {
                "FLASK_ENV": "production",
                "DATABASE_URL": "postgresql://app:secret@ep-example.neon.tech/appdb",
            },
        ):
            self.assertIn("sslmode=require", _database_url())
        with patch.dict(
            os.environ,
            {
                "FLASK_ENV": "production",
                "DATABASE_URL": "postgresql://app:secret@ep-example.neon.tech/appdb?sslmode=verify-full",
            },
        ):
            url = _database_url()
            self.assertIn("sslmode=verify-full", url)
            self.assertNotIn("sslmode=require", url)

    def test_test_database_url_is_ignored_outside_testing(self):
        with patch.dict(
            os.environ,
            {
                "FLASK_ENV": "production",
                "TEST_DATABASE_URL": "postgresql://test:test@localhost/test_db",
                "DATABASE_URL": "postgresql://app:app@localhost/app_db",
            },
        ):
            self.assertEqual(
                _database_url(),
                "postgresql+psycopg://app:app@localhost/app_db",
            )

    def test_production_rejects_mongodb_backend(self):
        with patch.dict(
            os.environ,
            {"FLASK_ENV": "production", "DATABASE_BACKEND": "mongodb"},
        ):
            with self.assertRaisesRegex(RuntimeError, "require PostgreSQL"):
                get_config()

    def setUp(self):
        with patch.dict(os.environ, {"FLASK_ENV": "testing"}):
            self.app = create_app(
                {
                    "TESTING": True,
                    "DATABASE_BACKEND": "postgres",
                    "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                    "JWT_SECRET_KEY": "relational-auth-test-secret",
                    "INSTITUTION_MFA_ENCRYPTION_KEY": Fernet.generate_key().decode("ascii"),
                }
            )
        self.mfa_secret = "JBSWY3DPEHPK3PXP"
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
        email_patcher = patch("services.account_lifecycle.send_account_action_email")
        self.mock_account_email = email_patcher.start()
        self.addCleanup(email_patcher.stop)
        self.email = "student@example.test"
        self.password = "correct-horse-battery"
        password_hash = bcrypt.generate_password_hash(self.password)
        if isinstance(password_hash, bytes):
            password_hash = password_hash.decode("utf-8")
        db.session.add(
            User(
                public_id="STU-TEST-USER",
                email=self.email,
                password_hash=password_hash,
                full_name="Test Student",
                role="Student",
                is_active=True,
                profile={},
            )
        )
        db.session.commit()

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

    def test_login_lockout_after_repeated_invalid_passwords(self):
        for _ in range(5):
            self.assertEqual(self._login("wrong-password").status_code, 401)
        locked = self._login()
        self.assertEqual(locked.status_code, 423)

    def test_account_activation_is_single_use_and_audited(self):
        pending = User(
            public_id="PENDING-ACTIVATION",
            email="pending@example.test",
            password_hash="unusable-placeholder-hash",
            full_name="Pending Account",
            role="Student",
            is_active=False,
            profile={},
        )
        db.session.add(pending)
        db.session.flush()
        token = issue_account_token(pending, "activation", timedelta(hours=1))
        db.session.commit()

        activated = self.client.post(
            "/auth/account/activate",
            json={"token": token, "password": "Secure-Activation-Password"},
        )
        self.assertEqual(activated.status_code, 200, activated.get_json())
        self.assertTrue(pending.is_active)
        self.assertIsNotNone(pending.email_verified_at)
        self.assertTrue(
            AuditEvent.query.filter_by(
                action="account.activated",
                resource_id=str(pending.id),
                outcome="success",
            ).one()
        )
        replay = self.client.post(
            "/auth/account/activate",
            json={"token": token, "password": "Another-Secure-Password"},
        )
        self.assertEqual(replay.status_code, 400)

    def test_password_reset_revokes_sessions_and_rejects_replay(self):
        login = self._login()
        access_token = login.get_json()["access_token"]
        user = User.query.filter_by(email=self.email).one()
        token = issue_account_token(
            user,
            "password_reset",
            timedelta(hours=1),
        )
        db.session.commit()

        reset = self.client.post(
            "/auth/password-reset/confirm",
            json={"token": token, "password": "Secure-New-Password-123"},
        )
        self.assertEqual(reset.status_code, 200, reset.get_json())
        old_session = self.client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        self.assertEqual(old_session.status_code, 401)
        replay = self.client.post(
            "/auth/password-reset/confirm",
            json={"token": token, "password": "Secure-Other-Password-123"},
        )
        self.assertEqual(replay.status_code, 400)
        self.assertTrue(
            AuditEvent.query.filter_by(
                action="account.password_reset",
                resource_id=str(user.id),
                outcome="success",
            ).one()
        )

    def test_expired_account_action_token_is_consumed(self):
        user = User.query.filter_by(email=self.email).one()
        token = issue_account_token(
            user,
            "password_reset",
            timedelta(seconds=-1),
        )
        db.session.commit()
        for _ in range(2):
            response = self.client.post(
                "/auth/password-reset/confirm",
                json={"token": token, "password": "Secure-New-Password-123"},
            )
            self.assertEqual(response.status_code, 400)

    def test_account_action_routes_reject_non_object_json(self):
        response = self.client.post("/auth/password-reset/confirm", json=["bad"])
        self.assertEqual(response.status_code, 400)

    def test_manager_recovery_code_is_single_use(self):
        codes, hashes = new_recovery_codes()
        manager = User.query.filter_by(email=self.email).one()
        manager.role = "Manager"
        manager.mfa_enabled = True
        manager.mfa_secret_encrypted = encrypt_secret(self.mfa_secret)
        manager.recovery_code_hashes = hashes
        db.session.commit()

        accepted = self.client.post(
            "/auth/login",
            json={
                "email": self.email,
                "password": self.password,
                "recovery_code": codes[0],
            },
        )
        self.assertEqual(accepted.status_code, 200, accepted.get_json())
        self.assertNotIn(
            hashes[0],
            User.query.filter_by(email=self.email).one().recovery_code_hashes,
        )

        replay = self.client.post(
            "/auth/login",
            json={
                "email": self.email,
                "password": self.password,
                "recovery_code": codes[0],
            },
        )
        self.assertEqual(replay.status_code, 401)

    def test_invitation_status_requires_tls_and_does_not_follow_redirects(self):
        with patch("services.manager_invitation.build_opener") as build_opener:
            self.assertEqual(
                check_central_invitation_status(
                    "http://control.example.test",
                    "bearer-token",
                ),
                "unknown",
            )
            build_opener.assert_not_called()

            opener = build_opener.return_value
            opener.open.side_effect = HTTPError(
                "https://control.example.test/api/v1/invitations/status",
                302,
                "Found",
                {"Location": "https://other.example.test/steal"},
                None,
            )
            self.assertEqual(
                check_central_invitation_status(
                    "https://control.example.test",
                    "bearer-token",
                ),
                "unknown",
            )
            opener.open.assert_called_once()
            opener.open.reset_mock()
            opener.open.side_effect = URLError("offline")
            self.assertIsNone(
                check_central_invitation_status(
                    "https://control.example.test",
                    "bearer-token",
                )
            )

        self.assertIsNone(
            check_central_invitation_status(
                None,
                "bearer-token",
            )
        )

    def test_public_registration_and_direct_setup_are_disabled(self):
        registration = self.client.post(
            "/auth/register",
            json={
                "full_name": "Unscoped User",
                "email": "unscoped@example.test",
                "password": "a-secure-password",
            },
        )
        self.assertEqual(registration.status_code, 403)
        self.assertIsNone(User.query.filter_by(email="unscoped@example.test").first())
        setup = self.client.post(
            "/setup/initialize",
            json={
                "institution_name": "Unscoped Institution",
                "institution_slug": "unscoped",
                "admin_email": "bypass@example.test",
                "admin_password": "a-long-initial-password",
            },
        )
        self.assertEqual(setup.status_code, 403)
        self.assertEqual(Organization.query.count(), 0)

    def test_signed_manager_invitation_is_local_single_use_and_institution_scoped(self):
        key = Ed25519PrivateKey.generate()
        with tempfile.TemporaryDirectory() as directory:
            public_key_path = Path(directory) / "manager-public.pem"
            public_key_path.write_bytes(
                key.public_key().public_bytes(
                    serialization.Encoding.PEM,
                    serialization.PublicFormat.SubjectPublicKeyInfo,
                )
            )
            institution_id = "registered-institution-123"
            self.app.config.update(
                INSTITUTION_ID=institution_id,
                MANAGER_INVITATION_SIGNING_PUBLIC_KEY_FILE=str(public_key_path),
                CONTROL_PLANE_URL=None,
            )
            now = int(datetime.now(timezone.utc).timestamp())
            payload = {
                "aud": "edunexus:first-manager",
                "invitation_id": "test-invitation-0001",
                "institution_id": institution_id,
                "institution_name": "Invitation Test College",
                "institution_slug": "invitation-test-college",
                "institution_type": "college",
                "email": "first.manager@example.test",
                "issued_at": now,
                "expires_at": now + 86400,
                "nonce": "x" * 43,
            }
            encoded_payload = base64.urlsafe_b64encode(
                json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
            ).rstrip(b"=").decode()
            signature = base64.urlsafe_b64encode(
                key.sign(
                    base64.urlsafe_b64decode(
                        encoded_payload + "=" * (-len(encoded_payload) % 4)
                    )
                )
            ).rstrip(b"=").decode()
            token = f"{encoded_payload}.{signature}"

            response = self.client.post(
                "/auth/invitations/accept",
                json={
                    "invitation": token,
                    "full_name": "First Manager",
                    "password": "manager-password-long-enough",
                },
            )
            self.assertEqual(response.status_code, 201, response.get_json())
            manager = User.query.filter_by(
                email="first.manager@example.test"
            ).one()
            organization = Organization.query.filter_by(
                slug="invitation-test-college"
            ).one()
            self.assertEqual(manager.role, "Manager")
            self.assertEqual(manager.organization_id, organization.id)
            self.assertEqual(ManagerInvitationAcceptance.query.count(), 1)
            enrollment = response.get_json()["mfa_setup"]
            self.assertEqual(len(enrollment["recovery_codes"]), 10)
            confirmed = self.client.post(
                "/auth/mfa/confirm",
                json={
                    "email": manager.email,
                    "password": "manager-password-long-enough",
                    "totp_code": totp(enrollment["secret"]),
                },
            )
            self.assertEqual(confirmed.status_code, 200, confirmed.get_json())
            manager_login = self.client.post(
                "/auth/login",
                json={
                    "email": manager.email,
                    "password": "manager-password-long-enough",
                    "totp_code": totp(enrollment["secret"]),
                },
            )
            self.assertEqual(manager_login.status_code, 200, manager_login.get_json())
            self.assertTrue(manager.mfa_enabled)

            replay = self.client.post(
                "/auth/invitations/accept",
                json={
                    "invitation": token,
                    "full_name": "First Manager",
                    "password": "manager-password-long-enough",
                },
            )
            self.assertEqual(replay.status_code, 409)

            mismatched_payload = dict(payload)
            mismatched_payload["invitation_id"] = "test-invitation-0002"
            mismatched_payload["institution_id"] = "another-institution"
            mismatch_bytes = json.dumps(
                mismatched_payload,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
            mismatch_token = ".".join(
                (
                    base64.urlsafe_b64encode(mismatch_bytes)
                    .rstrip(b"=")
                    .decode(),
                    base64.urlsafe_b64encode(key.sign(mismatch_bytes))
                    .rstrip(b"=")
                    .decode(),
                )
            )
            mismatch = self.client.post(
                "/auth/invitations/accept",
                json={
                    "invitation": mismatch_token,
                    "full_name": "Another Manager",
                    "password": "manager-password-long-enough",
                },
            )
            self.assertEqual(mismatch.status_code, 401)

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
            with self.assertRaisesRegex(RuntimeError, "requires a PostgreSQL DATABASE_URL"):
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
                side_effect=lambda name, _major: name,
            ), patch(
                "services.postgres_backup._postgres_server_major",
                return_value=16,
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
                "services.postgres_backup._postgres_server_major",
                return_value=16,
            ), patch(
                "services.postgres_backup._tool",
                side_effect=RuntimeError("pg_dump is missing"),
            ):
                with self.assertRaisesRegex(RuntimeError, "pg_dump is missing"):
                    create_postgres_backup()

            record = BackupRecord.query.order_by(BackupRecord.created_at.desc()).first()
            self.assertEqual(record.status, "failed")
            self.assertIn("pg_dump is missing", record.error_message)

    def test_backup_tool_must_match_postgres_server_major_version(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "pg_dump.exe"
            executable.write_bytes(b"test executable")
            self.app.config["POSTGRES_TOOLS_DIRECTORY"] = directory
            try:
                with patch(
                    "services.postgres_backup.shutil.which",
                    return_value=None,
                ), patch(
                    "services.postgres_backup._client_major",
                    return_value=18,
                ):
                    with self.assertRaisesRegex(
                        RuntimeError,
                        "PostgreSQL 16 client utility pg_dump was not found",
                    ):
                        _tool("pg_dump", 16)
            finally:
                self.app.config["POSTGRES_TOOLS_DIRECTORY"] = None

    def test_encrypted_restore_removes_plaintext_after_early_failure(self):
        key = Fernet.generate_key()
        original_key = self.app.config.get("BACKUP_ENCRYPTION_KEY")
        self.app.config["BACKUP_ENCRYPTION_KEY"] = key.decode("ascii")
        with tempfile.TemporaryDirectory() as directory:
            backup = Path(directory) / "backup.dump.enc"
            backup.write_bytes(Fernet(key).encrypt(b"test dump"))
            original_named_tempfile = tempfile.NamedTemporaryFile

            def create_restore_temp(**kwargs):
                kwargs["dir"] = directory
                return original_named_tempfile(**kwargs)

            try:
                with patch(
                    "services.postgres_backup.tempfile.NamedTemporaryFile",
                    side_effect=create_restore_temp,
                ), patch(
                    "services.postgres_backup._postgres_server_major",
                    side_effect=RuntimeError("test database unavailable"),
                ):
                    with self.assertRaisesRegex(
                        RuntimeError,
                        "test database unavailable",
                    ):
                        restore_postgres_backup(
                            backup,
                            "postgresql+psycopg://user:pass@localhost:5432/restore_test",
                        )
                self.assertEqual(list(Path(directory).iterdir()), [backup])
            finally:
                if original_key is None:
                    self.app.config.pop("BACKUP_ENCRYPTION_KEY", None)
                else:
                    self.app.config["BACKUP_ENCRYPTION_KEY"] = original_key

    def test_legacy_embedded_platform_authentication_is_retired(self):
        routes = {rule.rule for rule in self.app.url_map.iter_rules()}
        self.assertNotIn("/platform/login", routes)
        self.assertNotIn("/platform/health", routes)
        self.assertEqual(
            self.client.get("/platform/health").status_code,
            404,
        )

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
        user.mfa_enabled = True
        user.mfa_secret_encrypted = encrypt_secret(self.mfa_secret)
        db.session.commit()
        login = self.client.post(
            "/auth/login",
            json={
                "email": self.email,
                "password": self.password,
                "totp_code": totp(self.mfa_secret),
            },
        )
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

    def test_manager_department_academic_and_admin_workflows(self):
        organization = Organization(
            name="Migration Test Institute",
            slug="migration-test-institute",
            institution_type="college",
            status="active",
        )
        db.session.add(organization)
        db.session.flush()
        manager = User.query.filter_by(email=self.email).one()
        manager.role = "Manager"
        manager.organization_id = organization.id
        manager.mfa_enabled = True
        manager.mfa_secret_encrypted = encrypt_secret(self.mfa_secret)
        db.session.commit()

        login = self.client.post(
            "/auth/login",
            json={
                "email": self.email,
                "password": self.password,
                "totp_code": totp(self.mfa_secret),
            },
        )
        self.assertEqual(login.status_code, 200, login.get_json())
        headers = {
            "Authorization": f"Bearer {login.get_json()['access_token']}"
        }

        department_response = self.client.post(
            "/manager/create-department",
            headers=headers,
            json={"name": "Computer Science", "description": "CSE department"},
        )
        self.assertEqual(
            department_response.status_code,
            201,
            department_response.get_json(),
        )
        department_key = department_response.get_json()["department_key"]
        duplicate = self.client.post(
            "/manager/create-department",
            headers=headers,
            json={"name": "computer science"},
        )
        self.assertEqual(duplicate.status_code, 400)
        self.assertEqual(
            self.client.get("/manager/departments", headers=headers).status_code,
            200,
        )

        period_response = self.client.post(
            "/manager/create-year-sem",
            headers=headers,
            json={
                "department_key": department_key,
                "name": "Year 1",
                "type": "year",
                "start_month": 8,
                "end_month": 5,
            },
        )
        self.assertEqual(period_response.status_code, 201, period_response.get_json())
        period_id = period_response.get_json()["data"]["_id"]
        periods = self.client.get(
            f"/manager/years-sems/{department_key}",
            headers=headers,
        )
        self.assertEqual(periods.status_code, 200, periods.get_json())
        self.assertEqual(len(periods.get_json()["years"]), 1)
        updated_period = self.client.put(
            "/manager/year-sem",
            headers=headers,
            json={"id": period_id, "type": "year", "name": "Year One"},
        )
        self.assertEqual(updated_period.status_code, 200, updated_period.get_json())

        admin_response = self.client.post(
            "/manager/create-admin",
            headers=headers,
            json={
                "full_name": "Department Admin",
                "email": "department-admin@example.test",
            },
        )
        self.assertEqual(admin_response.status_code, 201, admin_response.get_json())
        admin_id = admin_response.get_json()["admin"]["id"]
        assigned = self.client.post(
            "/manager/assign-admin",
            headers=headers,
            json={"admin_id": admin_id, "department_key": department_key},
        )
        self.assertEqual(assigned.status_code, 200, assigned.get_json())
        admins = self.client.get("/manager/admins", headers=headers)
        self.assertEqual(admins.status_code, 200, admins.get_json())
        self.assertEqual(admins.get_json()["admins"][0]["department_key"], department_key)

        self.assertEqual(
            self.client.put(
                "/manager/update-admin",
                headers=headers,
                json={
                    "admin_id": admin_id,
                    "full_name": "Updated Department Admin",
                },
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                "/manager/toggle-admin-status",
                headers=headers,
                json={"admin_id": admin_id, "active": False},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                "/manager/change-admin-password",
                headers=headers,
                json={
                    "admin_id": admin_id,
                    "password": "new-secure-admin-password",
                },
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                "/manager/remove-admin-assignment",
                headers=headers,
                json={"admin_id": admin_id},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.delete(
                "/manager/year-sem",
                headers=headers,
                json={"id": period_id, "type": "year"},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.delete(
                "/manager/delete-department",
                headers=headers,
                json={"department_key": department_key},
            ).status_code,
            200,
        )

    def test_teacher_courses_messages_and_resources_use_relational_records(self):
        organization = Organization(
            name="Teacher Workflow Institute",
            slug="teacher-workflow-institute",
            institution_type="college",
            status="active",
        )
        db.session.add(organization)
        db.session.flush()
        department = OrganizationalUnit(
            organization_id=organization.id,
            unit_type="department",
            name="Science",
            code="SCI",
        )
        db.session.add(department)
        db.session.flush()
        period = AcademicPeriod(
            organization_id=organization.id,
            department_id=department.id,
            name="2026",
            period_type="year",
        )
        teacher = User.query.filter_by(email=self.email).one()
        teacher.role = "Teacher"
        teacher.organization_id = organization.id
        student_password = "student-workflow-password"
        student_hash = bcrypt.generate_password_hash(student_password)
        if isinstance(student_hash, bytes):
            student_hash = student_hash.decode("utf-8")
        student = User(
            organization_id=organization.id,
            public_id="STU-REL-001",
            full_name="Relational Student",
            email="relational-student@example.test",
            password_hash=student_hash,
            role="Student",
            is_active=True,
        )
        db.session.add_all([period, student])
        db.session.flush()
        course = Course(
            organization_id=organization.id,
            department_id=department.id,
            academic_period_id=period.id,
            code="SCI101",
            name="Science Foundations",
            is_active=True,
        )
        db.session.add(course)
        db.session.flush()
        db.session.add_all(
            [
                TeacherAssignment(
                    organization_id=organization.id,
                    teacher_id=teacher.id,
                    course_id=course.id,
                ),
                Enrollment(
                    organization_id=organization.id,
                    student_id=student.id,
                    course_id=course.id,
                    status="active",
                ),
            ]
        )
        db.session.commit()

        login = self._login()
        self.assertEqual(login.status_code, 200, login.get_json())
        headers = {
            "Authorization": f"Bearer {login.get_json()['access_token']}"
        }
        courses = self.client.get("/teacher/my-courses", headers=headers)
        self.assertEqual(courses.status_code, 200, courses.get_json())
        self.assertEqual(courses.get_json()[0]["course_id"], "SCI101")
        dashboard = self.client.get("/teacher/dashboard", headers=headers)
        self.assertEqual(dashboard.status_code, 200, dashboard.get_json())
        self.assertEqual(dashboard.get_json()["dashboard"]["total_courses"], 1)
        self.assertEqual(dashboard.get_json()["dashboard"]["total_students"], 1)
        course_students = self.client.get(
            "/teacher/course-students/SCI101",
            headers=headers,
        )
        self.assertEqual(course_students.status_code, 200, course_students.get_json())
        self.assertEqual(course_students.get_json()[0]["student_id"], "STU-REL-001")
        all_students = self.client.get("/teacher/all-students", headers=headers)
        self.assertEqual(all_students.status_code, 200, all_students.get_json())
        self.assertEqual(len(all_students.get_json()), 1)
        announcement = self.client.post(
            "/teacher/announcement",
            headers=headers,
            json={
                "course_id": "SCI101",
                "title": "Welcome",
                "content": "Welcome to science class.",
                "priority": "normal",
            },
        )
        self.assertEqual(announcement.status_code, 201, announcement.get_json())
        announcements = self.client.get("/teacher/announcements", headers=headers)
        self.assertEqual(announcements.status_code, 200, announcements.get_json())
        sent = self.client.post(
            "/teacher/send-message",
            headers=headers,
            json={
                "recipient_type": "student",
                "recipient_id": "STU-REL-001",
                "subject": "Science notes",
                "content": "Please review today's notes.",
            },
        )
        self.assertEqual(sent.status_code, 201, sent.get_json())
        sent_messages = self.client.get("/teacher/messages/sent", headers=headers)
        self.assertEqual(sent_messages.status_code, 200, sent_messages.get_json())
        self.assertEqual(len(sent_messages.get_json()), 1)
        self.assertEqual(
            self.client.get(
                f"/teacher/messages/{sent_messages.get_json()[0]['message_id']}",
                headers=headers,
            ).status_code,
            200,
        )
        inbound = DirectMessage(
            organization_id=organization.id,
            sender_id=student.id,
            receiver_id=teacher.id,
            subject="Question",
            content="Can you clarify this topic?",
        )
        db.session.add(inbound)
        db.session.commit()
        inbox = self.client.get("/teacher/messages/inbox", headers=headers)
        self.assertEqual(inbox.status_code, 200, inbox.get_json())
        self.assertEqual(len(inbox.get_json()), 1)
        read_message = self.client.get(
            f"/teacher/messages/{inbox.get_json()[0]['message_id']}",
            headers=headers,
        )
        self.assertEqual(read_message.status_code, 200, read_message.get_json())
        self.assertTrue(read_message.get_json()["is_read"])
        with tempfile.TemporaryDirectory(prefix="edunexus-resource-test-") as directory:
            with patch("routes.teacher_routes.UPLOAD_FOLDER", directory):
                upload = self.client.post(
                    "/teacher/upload-resource",
                    headers=headers,
                    data={
                        "course_id": "SCI101",
                        "resource_type": "notes",
                        "title": "Course handout",
                        "description": "Class notes",
                        "file": (BytesIO(b"Test course handout"), "handout.pdf"),
                    },
                    content_type="multipart/form-data",
                )
                self.assertEqual(upload.status_code, 201, upload.get_json())
                resource_id = upload.get_json()["data"]["file_id"]
                resources = self.client.get("/teacher/resources", headers=headers)
                self.assertEqual(resources.status_code, 200, resources.get_json())
                self.assertEqual(
                    resources.get_json()["data"]["resources"][0]["resource_id"],
                    resource_id,
                )
                downloaded = self.client.get(
                    f"/teacher/download-resource/{resource_id}",
                    headers=headers,
                )
                self.assertEqual(downloaded.status_code, 200)
                self.assertEqual(downloaded.get_data(), b"Test course handout")
                downloaded.close()
                student_login = self.client.post(
                    "/auth/login",
                    json={
                        "email": student.email,
                        "password": student_password,
                    },
                )
                self.assertEqual(student_login.status_code, 200)
                student_headers = {
                    "Authorization": (
                        f"Bearer {student_login.get_json()['access_token']}"
                    )
                }
                student_download = self.client.get(
                    f"/student/download-material/{resource_id}",
                    headers=student_headers,
                )
                self.assertEqual(
                    student_download.status_code,
                    200,
                    student_download.get_json(),
                )
                self.assertEqual(
                    student_download.get_data(),
                    b"Test course handout",
                )
                student_download.close()
                deleted = self.client.delete(
                    f"/teacher/resource/{resource_id}",
                    headers=headers,
                )
                self.assertEqual(deleted.status_code, 200, deleted.get_json())
                self.assertEqual(
                    self.client.get(
                        "/teacher/resources",
                        headers=headers,
                    ).get_json()["data"]["resources"],
                    [],
                )

    def test_admin_course_and_teacher_assignment_workflows(self):
        organization = Organization(
            name="Admin Workflow Institute",
            slug="admin-workflow-institute",
            institution_type="college",
            status="active",
        )
        db.session.add(organization)
        db.session.flush()
        department = OrganizationalUnit(
            organization_id=organization.id,
            unit_type="department",
            name="Engineering",
            code="ENG",
        )
        db.session.add(department)
        db.session.flush()
        admin_password = "admin-workflow-password"
        admin_hash = bcrypt.generate_password_hash(admin_password)
        if isinstance(admin_hash, bytes):
            admin_hash = admin_hash.decode("utf-8")
        admin = User(
            organization_id=organization.id,
            department_id=department.id,
            public_id="ADM-REL-001",
            full_name="Department Admin",
            email="admin-workflow@example.test",
            password_hash=admin_hash,
            role="Admin",
            is_active=True,
        )
        manager_password = "manager-workflow-password"
        manager_hash = bcrypt.generate_password_hash(manager_password)
        if isinstance(manager_hash, bytes):
            manager_hash = manager_hash.decode("utf-8")
        manager_mfa_secret = "JBSWY3DPEHPK3PXP"
        manager = User(
            organization_id=organization.id,
            public_id="MGR-REL-001",
            full_name="Institution Manager",
            email="manager-workflow@example.test",
            password_hash=manager_hash,
            role="Manager",
            is_active=True,
            mfa_enabled=True,
            mfa_secret_encrypted=encrypt_secret(manager_mfa_secret),
        )
        db.session.add_all([admin, manager])
        db.session.commit()

        login = self.client.post(
            "/auth/login",
            json={
                "email": admin.email,
                "password": admin_password,
            },
        )
        self.assertEqual(login.status_code, 200, login.get_json())
        headers = {
            "Authorization": f"Bearer {login.get_json()['access_token']}"
        }
        manager_login = self.client.post(
            "/auth/login",
            json={
                "email": manager.email,
                "password": manager_password,
                "totp_code": totp(manager_mfa_secret),
            },
        )
        self.assertEqual(manager_login.status_code, 200, manager_login.get_json())
        manager_headers = {
            "Authorization": f"Bearer {manager_login.get_json()['access_token']}"
        }
        dashboard = self.client.get("/admin/dashboard", headers=headers)
        self.assertEqual(dashboard.status_code, 200, dashboard.get_json())
        teacher_payload = {
            "full_name": "Created Teacher",
            "email": "created-teacher@example.test",
            "department_key": "ENG",
        }
        denied_teacher = self.client.post(
            "/admin/create-teacher",
            headers=headers,
            json=teacher_payload,
        )
        self.assertEqual(denied_teacher.status_code, 403)
        created_teacher = self.client.post(
            "/admin/create-teacher",
            headers=manager_headers,
            json=teacher_payload,
        )
        self.assertEqual(
            created_teacher.status_code,
            201,
            created_teacher.get_json(),
        )
        teacher_id = created_teacher.get_json()["teacher"]["teacher_id"]
        teacher = User.query.filter_by(public_id=teacher_id).one()
        activation_token = issue_account_token(
            teacher,
            "activation",
            timedelta(hours=1),
        )
        db.session.commit()
        activated = self.client.post(
            "/auth/account/activate",
            json={
                "token": activation_token,
                "password": "Secure-Teacher-Password-123",
            },
        )
        self.assertEqual(activated.status_code, 200, activated.get_json())
        teachers = self.client.get("/admin/teachers", headers=headers)
        self.assertEqual(teachers.status_code, 200, teachers.get_json())
        self.assertEqual(teachers.get_json()[0]["user_id"], teacher_id)
        librarian = self.client.post(
            "/manager/create-librarian",
            headers=manager_headers,
            json={
                "full_name": "Created Librarian",
                "email": "created-librarian@example.test",
            },
        )
        self.assertEqual(librarian.status_code, 201, librarian.get_json())
        denied_librarian = self.client.post(
            "/manager/create-librarian",
            headers=headers,
            json={
                "full_name": "Unauthorized Librarian",
                "email": "unauthorized-librarian@example.test",
            },
        )
        self.assertEqual(denied_librarian.status_code, 403)
        admin_message = self.client.post(
            "/admin/messages/send",
            headers=headers,
            json={
                "to_user_id": teacher_id,
                "subject": "Department update",
                "body": "Please review the new course schedule.",
            },
        )
        self.assertEqual(admin_message.status_code, 201, admin_message.get_json())
        admin_inbox = self.client.get("/admin/messages/inbox", headers=headers)
        self.assertEqual(admin_inbox.status_code, 200, admin_inbox.get_json())
        self.assertEqual(admin_inbox.get_json()["messages"][0]["direction"], "sent")
        year = self.client.post(
            "/admin/create-year-sem",
            headers=headers,
            json={"name": "2026", "type": "year", "start_month": "August"},
        )
        self.assertEqual(year.status_code, 201, year.get_json())
        duplicate_year = self.client.post(
            "/admin/create-year-sem",
            headers=headers,
            json={"name": "2026", "type": "year"},
        )
        self.assertEqual(duplicate_year.status_code, 409)
        course_response = self.client.post(
            "/admin/create-course",
            headers=headers,
            json={"course_name": "Computer Science", "year_sem_name": "2026"},
        )
        self.assertEqual(course_response.status_code, 201, course_response.get_json())
        course_id = course_response.get_json()["course"]["course_id"]
        courses = self.client.get("/admin/courses", headers=headers)
        self.assertEqual(courses.status_code, 200, courses.get_json())
        self.assertEqual(courses.get_json()["courses"][0]["course_id"], course_id)
        student_payload = {
            "full_name": "Created Student",
            "email": "created-student@example.test",
            "department_key": "ENG",
            "year_sem_id": str(AcademicPeriod.query.one().id),
        }
        denied_student = self.client.post(
            "/admin/create-student",
            headers=headers,
            json=student_payload,
        )
        self.assertEqual(denied_student.status_code, 403)
        student = self.client.post(
            "/admin/create-student",
            headers=manager_headers,
            json=student_payload,
        )
        self.assertEqual(student.status_code, 201, student.get_json())
        student_user = User.query.filter_by(
            public_id=student.get_json()["student"]["user_id"]
        ).one()
        student_activation_token = issue_account_token(
            student_user,
            "activation",
            timedelta(hours=1),
        )
        db.session.commit()
        student_activation = self.client.post(
            "/auth/account/activate",
            json={
                "token": student_activation_token,
                "password": "created-student-password",
            },
        )
        self.assertEqual(student_activation.status_code, 200, student_activation.get_json())
        students = self.client.get("/admin/students", headers=headers)
        self.assertEqual(students.status_code, 200, students.get_json())
        self.assertEqual(students.get_json()["students"][0]["user_id"], student.get_json()["student"]["user_id"])
        next_year = self.client.post(
            "/admin/create-year-sem",
            headers=headers,
            json={"name": "2027", "type": "year"},
        )
        self.assertEqual(next_year.status_code, 201, next_year.get_json())
        next_course = self.client.post(
            "/admin/create-course",
            headers=headers,
            json={"course_name": "Advanced Computer Science", "year_sem_name": "2027"},
        )
        self.assertEqual(next_course.status_code, 201, next_course.get_json())
        next_period = AcademicPeriod.query.filter_by(name="2027").one()
        promotion = self.client.post(
            "/admin/promote-students",
            headers=headers,
            json={
                "ids": [student.get_json()["student"]["user_id"]],
                "target_year_sem_id": str(next_period.id),
            },
        )
        self.assertEqual(promotion.status_code, 200, promotion.get_json())
        self.assertEqual(promotion.get_json()["promoted_count"], 1)
        student_record = User.query.filter_by(
            public_id=student.get_json()["student"]["user_id"]
        ).one()
        self.assertEqual(
            student_record.profile["academic_period_id"],
            str(next_period.id),
        )
        self.assertEqual(
            Enrollment.query.filter_by(
                student_id=student_record.id,
                course_id=Course.query.filter_by(code=next_course.get_json()["course"]["course_id"]).one().id,
                status="active",
            ).count(),
            1,
        )
        exported_report = self.client.get("/admin/reports/export", headers=headers)
        self.assertEqual(exported_report.status_code, 200)
        self.assertEqual(exported_report.mimetype, "application/pdf")
        student_login = self.client.post(
            "/auth/login",
            json={
                "email": "created-student@example.test",
                "password": "created-student-password",
            },
        )
        self.assertEqual(student_login.status_code, 200, student_login.get_json())
        student_headers = {
            "Authorization": f"Bearer {student_login.get_json()['access_token']}"
        }
        request_approval = self.client.post(
            "/student/profile/request-update",
            headers=student_headers,
            json={
                "updated_fields": {
                    "full_name": "Approved Student Name",
                    "phone": "555-0102",
                }
            },
        )
        self.assertEqual(
            request_approval.status_code,
            201,
            request_approval.get_json(),
        )
        admin_requests = self.client.get("/admin/update-requests", headers=headers)
        self.assertEqual(admin_requests.status_code, 200, admin_requests.get_json())
        approval = self.client.post(
            "/admin/approve-request",
            headers=headers,
            json={
                "request_id": request_approval.get_json()["request_id"],
            },
        )
        self.assertEqual(approval.status_code, 200, approval.get_json())
        created_student = User.query.filter_by(
            public_id=student.get_json()["student"]["user_id"]
        ).one()
        self.assertEqual(created_student.full_name, "Approved Student Name")
        self.assertEqual(created_student.profile["phone"], "555-0102")
        rejected_request = self.client.post(
            "/student/profile/request-update",
            headers=student_headers,
            json={"updated_fields": {"address": "New address"}},
        )
        self.assertEqual(rejected_request.status_code, 201)
        rejection = self.client.post(
            "/admin/reject-request",
            headers=headers,
            json={
                "request_id": rejected_request.get_json()["request_id"],
                "reason": "Please provide supporting details.",
            },
        )
        self.assertEqual(rejection.status_code, 200, rejection.get_json())
        student_requests = self.client.get(
            "/student/profile/update-requests",
            headers=student_headers,
        )
        self.assertEqual(student_requests.status_code, 200, student_requests.get_json())
        self.assertEqual(
            {item["status"] for item in student_requests.get_json()["requests"]},
            {"Approved", "Rejected"},
        )
        rejected_item = next(
            item
            for item in student_requests.get_json()["requests"]
            if item["status"] == "Rejected"
        )
        self.assertEqual(
            rejected_item["rejected_reason"],
            "Please provide supporting details.",
        )
        assigned = self.client.post(
            "/admin/assign-teacher",
            headers=headers,
            json={"teacher_id": teacher_id, "course_id": course_id},
        )
        self.assertEqual(assigned.status_code, 200, assigned.get_json())
        teacher_details = self.client.get(
            f"/admin/teacher/{teacher_id}",
            headers=headers,
        )
        self.assertEqual(teacher_details.status_code, 200, teacher_details.get_json())
        self.assertEqual(
            teacher_details.get_json()["teacher"]["department_name"],
            "Engineering",
        )
        self.assertEqual(
            teacher_details.get_json()["teaching_load"]["courses"],
            1,
        )
        self.assertEqual(
            teacher_details.get_json()["courses"][0]["course_id"],
            course_id,
        )
        teacher_stats = self.client.get("/admin/teacher-stats", headers=headers)
        self.assertEqual(teacher_stats.status_code, 200, teacher_stats.get_json())
        self.assertEqual(
            teacher_stats.get_json(),
            {
                "total_teachers": 1,
                "assigned_teachers": 1,
                "unassigned_teachers": 0,
            },
        )
        assignments = self.client.get("/admin/assigned-teachers", headers=headers)
        self.assertEqual(assignments.status_code, 200, assignments.get_json())
        self.assertEqual(assignments.get_json()["count"], 1)
        courses = self.client.get("/admin/courses", headers=headers)
        assigned_course = next(
            item
            for item in courses.get_json()["courses"]
            if item["course_id"] == course_id
        )
        self.assertEqual(assigned_course["teachers_assigned"], 1)
        unassigned = self.client.delete(
            "/admin/unassign-teacher",
            headers=headers,
            json={"teacher_id": teacher_id, "course_id": course_id},
        )
        self.assertEqual(unassigned.status_code, 200, unassigned.get_json())

        updated_student = self.client.put(
            f"/admin/students/{student.get_json()['student']['user_id']}",
            headers=headers,
            json={
                "full_name": "Updated Student",
                "email": "updated-student@example.test",
            },
        )
        self.assertEqual(updated_student.status_code, 200, updated_student.get_json())
        changed_student_password = self.client.put(
            "/admin/change-student-password",
            headers=headers,
            json={
                "student_id": student.get_json()["student"]["user_id"],
                "password": "updated-student-password",
            },
        )
        self.assertEqual(
            changed_student_password.status_code,
            200,
            changed_student_password.get_json(),
        )
        student_login = self.client.post(
            "/auth/login",
            json={
                "email": "updated-student@example.test",
                "password": "updated-student-password",
            },
        )
        self.assertEqual(student_login.status_code, 200, student_login.get_json())
        toggled_student = self.client.put(
            "/admin/toggle-student",
            headers=headers,
            json={"student_id": student.get_json()["student"]["user_id"]},
        )
        self.assertEqual(toggled_student.status_code, 200, toggled_student.get_json())
        self.assertFalse(toggled_student.get_json()["is_active"])
        self.assertEqual(
            self.client.post(
                "/auth/login",
                json={
                    "email": "updated-student@example.test",
                    "password": "updated-student-password",
                },
            ).status_code,
            403,
        )
        reactivated_student = self.client.put(
            "/admin/toggle-student",
            headers=headers,
            json={"student_id": student.get_json()["student"]["user_id"]},
        )
        self.assertTrue(reactivated_student.get_json()["is_active"])
        deactivated_student = self.client.delete(
            f"/admin/students/{student.get_json()['student']['user_id']}",
            headers=headers,
        )
        self.assertEqual(
            deactivated_student.status_code,
            200,
            deactivated_student.get_json(),
        )

        updated_teacher = self.client.put(
            "/admin/update-teacher",
            headers=headers,
            json={
                "teacher_id": teacher_id,
                "full_name": "Updated Teacher",
                "email": "updated-teacher@example.test",
                "max_load": 8,
            },
        )
        self.assertEqual(updated_teacher.status_code, 200, updated_teacher.get_json())
        teacher = User.query.filter_by(public_id=teacher_id, role="Teacher").one()
        self.assertEqual(teacher.profile["max_load"], 8)
        changed_teacher_password = self.client.put(
            "/admin/change-teacher-password",
            headers=headers,
            json={
                "teacher_id": teacher_id,
                "password": "updated-teacher-password",
            },
        )
        self.assertEqual(
            changed_teacher_password.status_code,
            200,
            changed_teacher_password.get_json(),
        )
        teacher_login = self.client.post(
            "/auth/login",
            json={
                "email": "updated-teacher@example.test",
                "password": "updated-teacher-password",
            },
        )
        self.assertEqual(teacher_login.status_code, 200, teacher_login.get_json())
        toggled_teacher = self.client.put(
            "/admin/toggle-teacher",
            headers=headers,
            json={"teacher_id": teacher_id},
        )
        self.assertEqual(toggled_teacher.status_code, 200, toggled_teacher.get_json())
        self.assertFalse(toggled_teacher.get_json()["is_active"])
        self.assertEqual(
            self.client.post(
                "/auth/login",
                json={
                    "email": "updated-teacher@example.test",
                    "password": "updated-teacher-password",
                },
            ).status_code,
            403,
        )

    def test_teacher_attendance_and_marks_use_relational_records(self):
        organization = Organization(
            name="Teacher Workflow Institute",
            slug="teacher-workflow-institute",
            institution_type="college",
            status="active",
        )
        db.session.add(organization)
        db.session.flush()
        department = OrganizationalUnit(
            organization_id=organization.id,
            unit_type="department",
            name="Science",
            code="SCI",
        )
        db.session.add(department)
        db.session.flush()
        period = AcademicPeriod(
            organization_id=organization.id,
            department_id=department.id,
            name="2026",
            period_type="year",
        )
        teacher = User.query.filter_by(email=self.email).one()
        teacher.role = "Teacher"
        teacher.organization_id = organization.id
        student_hash = bcrypt.generate_password_hash("student-workflow-password")
        if isinstance(student_hash, bytes):
            student_hash = student_hash.decode("utf-8")
        student = User(
            organization_id=organization.id,
            public_id="STU-REL-001",
            full_name="Relational Student",
            email="relational-student@example.test",
            password_hash=student_hash,
            role="Student",
            is_active=True,
        )
        db.session.add_all([period, student])
        db.session.flush()
        course = Course(
            organization_id=organization.id,
            department_id=department.id,
            academic_period_id=period.id,
            code="SCI101",
            name="Science Foundations",
            is_active=True,
        )
        db.session.add(course)
        db.session.flush()
        db.session.add_all(
            [
                TeacherAssignment(
                    organization_id=organization.id,
                    teacher_id=teacher.id,
                    course_id=course.id,
                ),
                Enrollment(
                    organization_id=organization.id,
                    student_id=student.id,
                    course_id=course.id,
                    status="active",
                ),
            ]
        )
        db.session.commit()
        login = self._login()
        self.assertEqual(login.status_code, 200, login.get_json())
        headers = {
            "Authorization": f"Bearer {login.get_json()['access_token']}"
        }
        attendance_payload = {
            "course_id": "SCI101",
            "student_id": "STU-REL-001",
            "date": "2026-02-01",
            "period": 2,
            "status": "Present",
            "remark": "Present in class",
        }
        marked = self.client.post(
            "/teacher/attendance/mark",
            headers=headers,
            json=attendance_payload,
        )
        self.assertEqual(marked.status_code, 201, marked.get_json())
        self.assertEqual(
            self.client.post(
                "/teacher/attendance/mark",
                headers=headers,
                json=attendance_payload,
            ).status_code,
            409,
        )
        records = self.client.get(
            "/teacher/attendance/view?course_id=SCI101&date=2026-02-01",
            headers=headers,
        )
        self.assertEqual(records.status_code, 200, records.get_json())
        self.assertEqual(records.get_json()["records"][0]["status"], "Present")
        history = self.client.get("/teacher/attendance-history", headers=headers)
        self.assertEqual(history.status_code, 200, history.get_json())
        self.assertEqual(history.get_json()[0]["attendance_count"], 1)
        attendance_id = records.get_json()["records"][0]["attendance_id"]
        updated_attendance = self.client.put(
            "/teacher/attendance/update",
            headers=headers,
            json={"attendance_id": attendance_id, "status": "Late", "remark": "Late"},
        )
        self.assertEqual(
            updated_attendance.status_code,
            200,
            updated_attendance.get_json(),
        )
        non_finite_marks = self.client.post(
            "/teacher/marks/add",
            headers=headers,
            json={
                "course_id": "SCI101",
                "student_id": "STU-REL-001",
                "assessment": "Quiz",
                "marks_obtained": 1,
                "total_marks": "NaN",
            },
        )
        self.assertEqual(non_finite_marks.status_code, 400)
        added_marks = self.client.post(
            "/teacher/marks/add",
            headers=headers,
            json={
                "course_id": "SCI101",
                "student_id": "STU-REL-001",
                "assessment": "Quiz",
                "marks_obtained": 18,
                "total_marks": 20,
                "remarks": "Good work",
            },
        )
        self.assertEqual(added_marks.status_code, 201, added_marks.get_json())
        mark = Mark.query.one()
        self.assertEqual(mark.marks_obtained, Decimal("18"))
        updated_marks = self.client.put(
            "/teacher/marks/update",
            headers=headers,
            json={
                "marks_id": str(mark.id),
                "marks_obtained": 19,
                "total_marks": 20,
                "remarks": "Excellent",
            },
        )
        self.assertEqual(updated_marks.status_code, 200, updated_marks.get_json())
        self.assertEqual(mark.feedback, "Excellent")
        assessment = db.session.get(Assessment, mark.assessment_id)
        assessment.status = "published"
        assessment.published_at = datetime.now(timezone.utc)
        db.session.commit()
        dashboard = self.client.get("/teacher/dashboard", headers=headers)
        self.assertEqual(dashboard.status_code, 200, dashboard.get_json())
        self.assertEqual(sum(dashboard.get_json()["dashboard"]["marks_distribution"]["values"]), 1)
        marks_history = self.client.get("/teacher/marks-history", headers=headers)
        self.assertEqual(marks_history.status_code, 200, marks_history.get_json())
        self.assertEqual(marks_history.get_json()[0]["student_count"], 1)
        performance = self.client.get(
            "/teacher/student/STU-REL-001/performance?course_id=SCI101",
            headers=headers,
        )
        self.assertEqual(performance.status_code, 200, performance.get_json())
        self.assertEqual(
            performance.get_json()["data"]["attendance_summary"]["late"],
            1,
        )
        analytics = self.client.get("/teacher/analytics/overview", headers=headers)
        self.assertEqual(analytics.status_code, 200, analytics.get_json())
        self.assertEqual(
            analytics.get_json()["analytics"]["course_summary"]["SCI101"]["avg_marks"],
            95.0,
        )
        export = self.client.get(
            "/teacher/attendance/export?course_id=SCI101",
            headers=headers,
        )
        self.assertEqual(export.status_code, 200)
        self.assertEqual(export.mimetype, "application/pdf")

        announcement = self.client.post(
            "/teacher/announcement",
            headers=headers,
            json={
                "course_id": "SCI101",
                "title": "Class update",
                "content": "Review the latest material.",
            },
        )
        self.assertEqual(announcement.status_code, 201, announcement.get_json())
        student_login = self.client.post(
            "/auth/login",
            json={
                "email": "relational-student@example.test",
                "password": "student-workflow-password",
            },
        )
        self.assertEqual(student_login.status_code, 200, student_login.get_json())
        student_headers = {
            "Authorization": f"Bearer {student_login.get_json()['access_token']}"
        }
        profile = self.client.get("/student/profile", headers=student_headers)
        self.assertEqual(profile.status_code, 200, profile.get_json())
        self.assertEqual(profile.get_json()["user_id"], "STU-REL-001")
        student_dashboard = self.client.get(
            "/student/dashboard",
            headers=student_headers,
        )
        self.assertEqual(
            student_dashboard.status_code,
            200,
            student_dashboard.get_json(),
        )
        self.assertEqual(
            student_dashboard.get_json()["dashboard"]["total_courses"],
            1,
        )
        courses = self.client.get("/student/my-courses", headers=student_headers)
        self.assertEqual(courses.status_code, 200, courses.get_json())
        self.assertEqual(courses.get_json()["courses"][0]["course_id"], "SCI101")
        teachers = self.client.get("/student/my-teachers", headers=student_headers)
        self.assertEqual(teachers.status_code, 200, teachers.get_json())
        self.assertEqual(teachers.get_json()[0]["course_id"], "SCI101")
        attendance = self.client.get(
            "/student/attendance/view?course_id=SCI101",
            headers=student_headers,
        )
        self.assertEqual(attendance.status_code, 200, attendance.get_json())
        self.assertEqual(attendance.get_json()["records"][0]["status"], "late")
        attendance_summary = self.client.get(
            "/student/attendance",
            headers=student_headers,
        )
        self.assertEqual(attendance_summary.status_code, 200)
        self.assertEqual(attendance_summary.get_json()["late"], 1)
        student_marks = self.client.get(
            "/student/marks/view?course_id=SCI101",
            headers=student_headers,
        )
        self.assertEqual(student_marks.status_code, 200, student_marks.get_json())
        self.assertEqual(student_marks.get_json()["marks"][0]["percentage"], 95.0)
        marks_summary = self.client.get("/student/marks", headers=student_headers)
        self.assertEqual(marks_summary.status_code, 200, marks_summary.get_json())
        self.assertEqual(marks_summary.get_json()["average_marks"], 95.0)
        analytics = self.client.get(
            "/student/analytics/performance?course_id=SCI101",
            headers=student_headers,
        )
        self.assertEqual(analytics.status_code, 200, analytics.get_json())
        student_report = self.client.get(
            "/student/report/download",
            headers=student_headers,
        )
        self.assertEqual(student_report.status_code, 200)
        self.assertEqual(student_report.mimetype, "application/pdf")
        announcements = self.client.get(
            "/student/announcements",
            headers=student_headers,
        )
        self.assertEqual(announcements.status_code, 200, announcements.get_json())
        self.assertEqual(len(announcements.get_json()["announcements"]), 1)

        profile_request = self.client.post(
            "/student/profile/request-update",
            headers=student_headers,
            json={"updated_fields": {"phone": "555-0101"}},
        )
        self.assertEqual(profile_request.status_code, 201, profile_request.get_json())
        requests = self.client.get(
            "/student/profile/update-requests",
            headers=student_headers,
        )
        self.assertEqual(requests.status_code, 200, requests.get_json())
        self.assertEqual(requests.get_json()["requests"][0]["status"], "Pending")
        message = self.client.post(
            "/student/messages",
            headers=student_headers,
            json={
                "teacher_id": teacher.public_id,
                "subject": "Question",
                "message": "Could you clarify the assignment?",
            },
        )
        self.assertEqual(message.status_code, 201, message.get_json())
        sent_messages = self.client.get(
            "/student/messages/sent",
            headers=student_headers,
        )
        self.assertEqual(sent_messages.status_code, 200, sent_messages.get_json())
        self.assertEqual(
            sent_messages.get_json()[0]["message_id"],
            message.get_json()["message_id"],
        )
        message_detail = self.client.get(
            f"/student/messages/{message.get_json()['message_id']}",
            headers=student_headers,
        )
        self.assertEqual(message_detail.status_code, 200, message_detail.get_json())
        with tempfile.TemporaryDirectory(prefix="edunexus-profile-test-") as directory:
            self.app.config["UPLOAD_FOLDER"] = directory
            picture = self.client.post(
                "/student/profile/upload-picture",
                headers=student_headers,
                data={"file": (BytesIO(b"test image bytes"), "avatar.png")},
                content_type="multipart/form-data",
            )
            self.assertEqual(picture.status_code, 200, picture.get_json())
            self.assertEqual(
                User.query.filter_by(public_id="STU-REL-001")
                .one()
                .profile["profile_picture"],
                picture.get_json()["data"]["filename"],
            )
        bulk_attendance = self.client.post(
            "/teacher/attendance/bulk",
            headers=headers,
            json={
                "records": [
                    {
                        "course_id": "SCI101",
                        "student_id": "STU-REL-001",
                        "date": "2026-02-02",
                        "period": 2,
                        "status": "Present",
                    }
                ]
            },
        )
        self.assertEqual(
            bulk_attendance.status_code,
            201,
            bulk_attendance.get_json(),
        )
        self.assertEqual(bulk_attendance.get_json()["data"]["inserted"], 1)
        bulk_marks = self.client.post(
            "/teacher/marks/bulk",
            headers=headers,
            json={
                "records": [
                    {
                        "course_id": "SCI101",
                        "student_id": "STU-REL-001",
                        "assessment": "Final",
                        "marks_obtained": 85,
                        "total_marks": 100,
                    }
                ]
            },
        )
        self.assertEqual(bulk_marks.status_code, 201, bulk_marks.get_json())
        self.assertEqual(bulk_marks.get_json()["data"]["inserted"], 1)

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
                    mfa_secret_encrypted=(
                        encrypt_secret(self.mfa_secret)
                        if role == "Manager"
                        else None
                    ),
                    mfa_enabled=role == "Manager",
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
                json={
                    "email": email,
                    "password": role_password if role != "Student" else self.password,
                    **(
                        {"totp_code": totp(self.mfa_secret)}
                        if role == "Manager"
                        else {}
                    ),
                },
            )
            self.assertEqual(response.status_code, 200, response.get_json())
            self.assertEqual(response.get_json()["user"]["role"], role)

    def test_librarian_book_loan_and_fine_workflows(self):
        organization = Organization(
            name="Library Workflow Institute",
            slug="library-workflow-institute",
            institution_type="college",
            status="active",
        )
        db.session.add(organization)
        db.session.flush()
        librarian_password = "librarian-workflow-password"
        password_hash = bcrypt.generate_password_hash(librarian_password)
        if isinstance(password_hash, bytes):
            password_hash = password_hash.decode("utf-8")
        librarian = User(
            organization_id=organization.id,
            public_id="LIB-REL-001",
            full_name="Relational Librarian",
            email="librarian-workflow@example.test",
            password_hash=password_hash,
            role="Librarian",
            is_active=True,
        )
        student = User(
            organization_id=organization.id,
            public_id="STU-LIB-001",
            full_name="Library Student",
            email="library-student@example.test",
            password_hash=password_hash,
            role="Student",
            is_active=True,
        )
        db.session.add_all([librarian, student])
        db.session.commit()
        login = self.client.post(
            "/auth/login",
            json={
                "email": librarian.email,
                "password": librarian_password,
            },
        )
        self.assertEqual(login.status_code, 200, login.get_json())
        headers = {
            "Authorization": f"Bearer {login.get_json()['access_token']}"
        }
        added = self.client.post(
            "/librarian/books/add",
            headers=headers,
            json={
                "title": "Relational Databases",
                "author": "A. Writer",
                "category": "Technology",
                "publisher": "Edu Press",
                "total_copies": 2,
            },
        )
        self.assertEqual(added.status_code, 201, added.get_json())
        book_id = added.get_json()["data"]["book_id"]
        books = self.client.get("/librarian/books", headers=headers)
        self.assertEqual(books.status_code, 200, books.get_json())
        search = self.client.get(
            "/librarian/books/search?q=Relational",
            headers=headers,
        )
        self.assertEqual(search.status_code, 200, search.get_json())
        self.assertTrue(search.get_json()["data"]["items"])
        updated = self.client.put(
            f"/librarian/books/update/{book_id}",
            headers=headers,
            json={"description": "Database fundamentals", "total_copies": 3},
        )
        self.assertEqual(updated.status_code, 200, updated.get_json())
        today = datetime.utcnow().date()
        past_due = (today - timedelta(days=5)).isoformat()
        issue = self.client.post(
            "/librarian/books/issue",
            headers=headers,
            json={
                "book_id": book_id,
                "student_id": student.public_id,
                "issue_date": (today - timedelta(days=20)).isoformat(),
                "due_date": past_due,
            },
        )
        self.assertEqual(issue.status_code, 201, issue.get_json())
        issue_id = issue.get_json()["data"]["issue_id"]
        active = self.client.get("/librarian/active-issues", headers=headers)
        self.assertEqual(active.status_code, 200, active.get_json())
        details = self.client.get(
            f"/librarian/issue-details/{issue_id}",
            headers=headers,
        )
        self.assertEqual(details.status_code, 200, details.get_json())
        overdue = self.client.get("/librarian/books/overdue", headers=headers)
        self.assertEqual(overdue.status_code, 200, overdue.get_json())
        history = self.client.get(
            f"/librarian/students/{student.public_id}/history",
            headers=headers,
        )
        self.assertEqual(history.status_code, 200, history.get_json())
        returned = self.client.post(
            "/librarian/books/return",
            headers=headers,
            json={"issue_id": issue_id, "return_date": today.isoformat()},
        )
        self.assertEqual(returned.status_code, 200, returned.get_json())
        self.assertGreater(returned.get_json()["data"]["fine_amount"], 0)
        fines = self.client.get("/librarian/fines", headers=headers)
        self.assertEqual(fines.status_code, 200, fines.get_json())
        fine_id = fines.get_json()["data"]["fines"][0]["fine_id"]
        paid = self.client.post(
            "/librarian/fines/pay",
            headers=headers,
            json={
                "fine_id": fine_id,
                "payment_method": "cash",
                "receipt_number": "R-001",
            },
        )
        self.assertEqual(paid.status_code, 200, paid.get_json())
        self.assertEqual(
            self.client.get(
                "/librarian/fines?status=Paid",
                headers=headers,
            ).status_code,
            200,
        )
        second_issue = self.client.post(
            "/librarian/books/issue",
            headers=headers,
            json={
                "book_id": book_id,
                "student_id": student.public_id,
                "issue_date": today.isoformat(),
                "due_date": (today + timedelta(days=14)).isoformat(),
            },
        )
        self.assertEqual(second_issue.status_code, 201, second_issue.get_json())
        renewed = self.client.post(
            "/librarian/books/renew",
            headers=headers,
            json={"issue_id": second_issue.get_json()["data"]["issue_id"], "days": 7},
        )
        self.assertEqual(renewed.status_code, 200, renewed.get_json())
        returned_again = self.client.post(
            "/librarian/books/return",
            headers=headers,
            json={
                "issue_id": second_issue.get_json()["data"]["issue_id"],
                "return_date": today.isoformat(),
            },
        )
        self.assertEqual(returned_again.status_code, 200, returned_again.get_json())
        self.assertEqual(
            self.client.get("/librarian/categories", headers=headers).status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/librarian/books/popular", headers=headers).status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/librarian/dashboard", headers=headers).status_code,
            200,
        )
        for report_type in (
            "issue_return",
            "popular_books",
            "overdue",
            "student_activity",
            "category_wise",
        ):
            response = self.client.get(
                f"/librarian/reports/data/{report_type}",
                headers=headers,
            )
            self.assertEqual(response.status_code, 200, response.get_json())
        report = self.client.get("/librarian/reports/library", headers=headers)
        self.assertEqual(report.status_code, 200)
        self.assertEqual(report.mimetype, "application/pdf")
        deleted = self.client.delete(
            f"/librarian/books/delete/{book_id}",
            headers=headers,
        )
        self.assertEqual(deleted.status_code, 200, deleted.get_json())

    def test_manual_finance_fee_assignment_payment_and_student_account(self):
        organization = Organization(
            name="Finance College",
            slug="finance-college",
            institution_type="college",
            status="active",
        )
        db.session.add(organization)
        db.session.flush()

        password_hash = bcrypt.generate_password_hash("finance-test-password")
        if isinstance(password_hash, bytes):
            password_hash = password_hash.decode("utf-8")
        manager = User(
            organization_id=organization.id,
            public_id="MGR-FINANCE",
            full_name="Finance Manager",
            email="finance-manager@example.test",
            password_hash=password_hash,
            role="Manager",
            is_active=True,
        )
        student = User(
            organization_id=organization.id,
            public_id="STU-FINANCE",
            full_name="Finance Student",
            email="finance-student@example.test",
            password_hash=password_hash,
            role="Student",
            is_active=True,
        )
        db.session.add_all([manager, student])
        db.session.commit()

        manager_access, _ = issue_tokens(manager)
        student_access, _ = issue_tokens(student)
        db.session.commit()
        manager_headers = {"Authorization": f"Bearer {manager_access}"}
        student_headers = {"Authorization": f"Bearer {student_access}"}

        structure = self.client.post(
            "/manager/finance/fee-structures",
            headers=manager_headers,
            json={"name": "Tuition", "amount": "1000.00", "due_on": "2026-12-31"},
        )
        self.assertEqual(structure.status_code, 201, structure.get_json())
        fee_id = structure.get_json()["fee_structure"]["id"]

        assignment = self.client.post(
            "/manager/finance/assignments",
            headers=manager_headers,
            json={
                "student_id": "STU-FINANCE",
                "fee_structure_id": fee_id,
                "concession_amount": "100.00",
            },
        )
        self.assertEqual(assignment.status_code, 201, assignment.get_json())
        assignment_id = assignment.get_json()["assignment_id"]

        payment = self.client.post(
            "/manager/finance/payments",
            headers=manager_headers,
            json={
                "assignment_id": assignment_id,
                "amount": "400.00",
                "method": "cash",
                "reference": "RCPT-001",
            },
        )
        self.assertEqual(payment.status_code, 201, payment.get_json())
        self.assertFalse(payment.get_json()["gateway_confirmed"])

        final_payment = self.client.post(
            "/manager/finance/payments",
            headers=manager_headers,
            json={
                "assignment_id": assignment_id,
                "amount": "500.00",
                "method": "manual_online",
            },
        )
        self.assertEqual(final_payment.status_code, 201, final_payment.get_json())
        self.assertFalse(final_payment.get_json()["gateway_confirmed"])

        account = self.client.get(
            "/student/finance/account",
            headers=student_headers,
        )
        self.assertEqual(account.status_code, 200, account.get_json())
        account_row = account.get_json()["accounts"][0]
        self.assertEqual(account_row["payable_amount"], "900.00")
        self.assertEqual(account_row["paid_amount"], "900.00")
        self.assertEqual(account_row["outstanding_amount"], "0")
        self.assertEqual(account_row["status"], "paid")


if __name__ == "__main__":
    unittest.main()
