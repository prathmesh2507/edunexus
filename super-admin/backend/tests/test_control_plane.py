import base64
import hashlib
import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.exceptions import InvalidSignature
from sqlalchemy import inspect, select


def uuid_value(value):
    from uuid import UUID
    return UUID(value)


TEMP_DIRECTORY = tempfile.TemporaryDirectory(prefix="platform-test-")
KEY_PATH = Path(TEMP_DIRECTORY.name) / "license-test-key.pem"
PRIVATE_KEY = Ed25519PrivateKey.generate()
KEY_PATH.write_bytes(PRIVATE_KEY.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
))
PUBLIC_KEY_PATH = Path(TEMP_DIRECTORY.name) / "license-test-public-key.pem"
PUBLIC_KEY_PATH.write_bytes(PRIVATE_KEY.public_key().public_bytes(
    serialization.Encoding.PEM,
    serialization.PublicFormat.SubjectPublicKeyInfo,
))
INVITATION_PRIVATE_KEY = Ed25519PrivateKey.generate()
INVITATION_PRIVATE_KEY_PATH = Path(TEMP_DIRECTORY.name) / "invitation-private.pem"
INVITATION_PRIVATE_KEY_PATH.write_bytes(INVITATION_PRIVATE_KEY.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
))
INVITATION_PUBLIC_KEY_PATH = Path(TEMP_DIRECTORY.name) / "invitation-public.pem"
INVITATION_PUBLIC_KEY_PATH.write_bytes(INVITATION_PRIVATE_KEY.public_key().public_bytes(
    serialization.Encoding.PEM,
    serialization.PublicFormat.SubjectPublicKeyInfo,
))

environment = {
    "FLASK_ENV": "testing",
    "SUPER_ADMIN_SECRET_KEY": "test-super-admin-secret-key-123456789",
    "SUPER_ADMIN_JWT_SECRET_KEY": "test-super-admin-jwt-secret-key-987654321",
    "SUPER_ADMIN_DATABASE_URL": "sqlite://",
    "PLATFORM_MFA_ENCRYPTION_KEY": Fernet.generate_key().decode("ascii"),
    "LICENSE_SIGNING_PRIVATE_KEY_FILE": str(KEY_PATH),
    "LICENSE_SIGNING_PUBLIC_KEY_FILE": str(PUBLIC_KEY_PATH),
    "RELEASE_SIGNING_PRIVATE_KEY_FILE": str(KEY_PATH),
    "RELEASE_SIGNING_PUBLIC_KEY_FILE": str(PUBLIC_KEY_PATH),
    "MANAGER_INVITATION_SIGNING_PRIVATE_KEY_FILE": str(INVITATION_PRIVATE_KEY_PATH),
    "MANAGER_INVITATION_SIGNING_PUBLIC_KEY_FILE": str(INVITATION_PUBLIC_KEY_PATH),
}
with patch.dict(os.environ, environment):
    from app import create_app, platform_host_is_allowed, normalize_platform_host_header
    from extensions import bcrypt, db
    from models import InstitutionRegistry, ManagerInvitation, PlatformUser, SubscriptionPlan
    from security.auth import decrypt_mfa_secret, encrypt_mfa_secret, totp


class ControlPlaneTests(unittest.TestCase):
    def test_production_platform_host_header_helper_rejects_unknown_hosts(self):
        hosts = ["control.example.test", "localhost"]
        self.assertTrue(platform_host_is_allowed("control.example.test", hosts))
        self.assertTrue(platform_host_is_allowed("control.example.test:5100", hosts))
        self.assertTrue(platform_host_is_allowed("LOCALHOST", hosts))
        self.assertFalse(platform_host_is_allowed("institution.example.test", hosts))
        self.assertEqual(normalize_platform_host_header("[::1]:5100"), "::1")

    def test_neon_platform_database_url_preserves_sslmode(self):
        with patch.dict(
            os.environ,
            {
                "FLASK_ENV": "production",
                "SUPER_ADMIN_DATABASE_URL": "postgresql://platform:secret@ep-example.neon.tech/platformdb",
            },
        ):
            from config import _super_admin_database_url

            url = _super_admin_database_url()
            self.assertIn("sslmode=require", url)

    def test_non_testing_control_plane_rejects_sqlite(self):
        with self.assertRaisesRegex(RuntimeError, "requires its own PostgreSQL database"):
            create_app({
                "TESTING": False,
                "SECRET_KEY": environment["SUPER_ADMIN_SECRET_KEY"],
                "JWT_SECRET_KEY": environment["SUPER_ADMIN_JWT_SECRET_KEY"],
                "SQLALCHEMY_DATABASE_URI": "sqlite://",
                "PLATFORM_MFA_ENCRYPTION_KEY": environment["PLATFORM_MFA_ENCRYPTION_KEY"],
            })

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="platform-case-")
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": environment["SUPER_ADMIN_SECRET_KEY"],
            "JWT_SECRET_KEY": environment["SUPER_ADMIN_JWT_SECRET_KEY"],
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "PLATFORM_MFA_ENCRYPTION_KEY": environment["PLATFORM_MFA_ENCRYPTION_KEY"],
            "LICENSE_SIGNING_PRIVATE_KEY_FILE": str(KEY_PATH),
            "LICENSE_SIGNING_PUBLIC_KEY_FILE": str(PUBLIC_KEY_PATH),
            "RELEASE_SIGNING_PRIVATE_KEY_FILE": str(KEY_PATH),
            "RELEASE_SIGNING_PUBLIC_KEY_FILE": str(PUBLIC_KEY_PATH),
            "MANAGER_INVITATION_SIGNING_PRIVATE_KEY_FILE": str(INVITATION_PRIVATE_KEY_PATH),
            "MANAGER_INVITATION_SIGNING_PUBLIC_KEY_FILE": str(INVITATION_PUBLIC_KEY_PATH),
            "ARTIFACT_DIRECTORY": str(Path(self.directory.name) / "artifacts"),
            "PLATFORM_BACKUP_DIRECTORY": str(Path(self.directory.name) / "backups"),
            "PLATFORM_BACKUP_ENCRYPTION_KEY": Fernet.generate_key().decode("ascii"),
            "TELEMETRY_ENABLED": True,
            "RATELIMIT_ENABLED": False,
        })
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.secret = "JBSWY3DPEHPK3PXP"
        self.user = PlatformUser(
            email="owner@example.test",
            full_name="Test Owner",
            password_hash=bcrypt.generate_password_hash("test-platform-password-long").decode("utf-8"),
            role="SUPER_MANAGER",
            mfa_secret_encrypted=encrypt_mfa_secret(self.secret),
            recovery_code_hashes=[],
        )
        db.session.add(self.user)
        db.session.commit()
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()
        self.directory.cleanup()

    def login(self, role=None):
        response = self.client.post("/api/v1/auth/login", json={
            "email": self.user.email,
            "password": "test-platform-password-long",
            "totp_code": totp(self.secret),
        })
        self.assertEqual(response.status_code, 200, response.get_json())
        payload = response.get_json()
        self.user = db.session.get(PlatformUser, self.user.id)
        return {"Authorization": f"Bearer {payload['access_token']}"}

    def test_platform_auth_mfa_logout_and_session_revocation(self):
        denied = self.client.get("/api/v1/dashboard/overview")
        self.assertEqual(denied.status_code, 401)
        invalid = self.client.post("/api/v1/auth/login", json={
            "email": self.user.email,
            "password": "wrong-password",
            "totp_code": "000000",
        })
        self.assertEqual(invalid.status_code, 401)
        headers = self.login()
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=headers).status_code, 200)
        session = self.client.get("/api/v1/auth/sessions", headers=headers).get_json()[0]
        logout = self.client.post("/api/v1/auth/logout", headers=headers)
        self.assertEqual(logout.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=headers).status_code, 401)
        self.assertEqual(session["id"] is not None, True)

    def test_owner_bootstrap_is_one_time_and_requires_mfa_setup(self):
        db.session.delete(self.user)
        db.session.commit()
        password = "Bootstrap-Owner-Password-123!"
        runner = self.app.test_cli_runner()
        created = runner.invoke(
            args=["bootstrap-super-manager", "--email", "first-owner@example.test", "--full-name", "First Owner"],
            input=f"{password}\n{password}\n",
        )
        self.assertEqual(created.exit_code, 0, created.output)
        user = db.session.scalar(select(PlatformUser).where(PlatformUser.email == "first-owner@example.test"))
        self.assertIsNotNone(user)
        self.assertEqual(len(user.recovery_code_hashes), 10)
        self.assertNotEqual(decrypt_mfa_secret(user.mfa_secret_encrypted), "")
        disabled = runner.invoke(
            args=["bootstrap-super-manager", "--email", "second-owner@example.test", "--full-name", "Second Owner"],
            input=f"{password}\n{password}\n",
        )
        self.assertNotEqual(disabled.exit_code, 0)
        self.assertIn("bootstrap is disabled", disabled.output)

    def test_institution_plan_license_and_activation_checks(self):
        headers = self.login()
        created = self.client.post("/api/v1/institutions", headers=headers, json={
            "institution_code": "NORTH-001",
            "name": "North College",
            "institution_type": "college",
            "official_email": "contact@north.example",
        })
        self.assertEqual(created.status_code, 201, created.get_json())
        institution_id = created.get_json()["id"]
        duplicate = self.client.post("/api/v1/institutions", headers=headers, json={
            "institution_code": "NORTH-001",
            "name": "Duplicate College",
            "institution_type": "college",
            "official_email": "duplicate@example.test",
        })
        self.assertEqual(duplicate.status_code, 409)

        plan = self.client.post("/api/v1/plans", headers=headers, json={
            "code": "basic",
            "name": "Basic",
            "limits": {"students": 250},
            "modules": ["core", "library"],
        })
        self.assertEqual(plan.status_code, 201, plan.get_json())
        license_response = self.client.post("/api/v1/licenses/issue", headers=headers, json={
            "institution_id": institution_id,
            "plan_id": plan.get_json()["id"],
            "expires_on": (date.today() + timedelta(days=365)).isoformat(),
            "student_limit": 250,
        })
        self.assertEqual(license_response.status_code, 201, license_response.get_json())
        doc = license_response.get_json()["license"]["signed_document"]
        canonical = json.dumps(doc["payload"], sort_keys=True, separators=(",", ":")).encode("utf-8")
        PRIVATE_KEY.public_key().verify(base64.b64decode(doc["signature"]), canonical)
        self.assertEqual(doc["payload"]["institution_id"], institution_id)
        expired = self.client.post("/api/v1/licenses/issue", headers=headers, json={
            "institution_id": institution_id,
            "plan_id": plan.get_json()["id"],
            "expires_on": (date.today() - timedelta(days=1)).isoformat(),
        })
        self.assertEqual(expired.status_code, 400, expired.get_json())
        modified_payload = dict(doc["payload"], institution_id=str(uuid4()))
        with self.assertRaises(InvalidSignature):
            PRIVATE_KEY.public_key().verify(
                base64.b64decode(doc["signature"]),
                json.dumps(modified_payload, sort_keys=True, separators=(",", ":")).encode("utf-8"),
            )
        altered_signature = bytearray(base64.b64decode(doc["signature"]))
        altered_signature[0] ^= 1
        with self.assertRaises(InvalidSignature):
            PRIVATE_KEY.public_key().verify(bytes(altered_signature), canonical)

        blocked = self.client.post(f"/api/v1/institutions/{institution_id}/activate", headers=headers)
        self.assertEqual(blocked.status_code, 409)
        deployment = self.client.post("/api/v1/deployments", headers=headers, json={
            "institution_id": institution_id,
            "installation_id": "north-campus-prod",
            "deployment_type": "self_hosted",
        })
        self.assertEqual(deployment.status_code, 201, deployment.get_json())
        activated = self.client.post(f"/api/v1/institutions/{institution_id}/activate", headers=headers)
        self.assertEqual(activated.status_code, 200)

        archived = self.client.post(f"/api/v1/institutions/{institution_id}/archive", headers=headers)
        self.assertEqual(archived.status_code, 200)
        restored = self.client.post(f"/api/v1/institutions/{institution_id}/restore", headers=headers)
        self.assertEqual(restored.status_code, 200)

    def test_manager_invitation_email_signature_acceptance_and_revocation_status(self):
        headers = self.login()
        institution = self.client.post(
            "/api/v1/institutions",
            headers=headers,
            json={
                "institution_code": "INVITE-001",
                "name": "Invitation College",
                "institution_type": "college",
                "official_email": "contact@invite.example",
            },
        ).get_json()
        deployment = self.client.post(
            "/api/v1/deployments",
            headers=headers,
            json={
                "institution_id": institution["id"],
                "installation_id": "invite-college-prod",
                "deployment_type": "self_hosted",
                "application_url": "https://invite.example",
            },
        )
        self.assertEqual(deployment.status_code, 201, deployment.get_json())

        with patch("app._send_manager_invitation") as send_email:
            response = self.client.post(
                f"/api/v1/institutions/{institution['id']}/manager-invitations",
                headers=headers,
                json={"email": "first.manager@invite.example"},
            )
        self.assertEqual(response.status_code, 201, response.get_json())
        self.assertEqual(response.get_json()["status"], "sent")
        self.assertNotIn("token", response.get_json())
        send_email.assert_called_once()
        invitation_url = send_email.call_args.args[1]
        token = invitation_url.split("#token=", 1)[1]
        encoded_payload, encoded_signature = token.split(".", 1)
        payload_bytes = base64.urlsafe_b64decode(
            encoded_payload + "=" * (-len(encoded_payload) % 4)
        )
        signature = base64.urlsafe_b64decode(
            encoded_signature + "=" * (-len(encoded_signature) % 4)
        )
        INVITATION_PRIVATE_KEY.public_key().verify(signature, payload_bytes)
        payload = json.loads(payload_bytes)
        self.assertEqual(payload["institution_id"], institution["id"])
        self.assertEqual(payload["email"], "first.manager@invite.example")
        self.assertLessEqual(payload["expires_at"] - payload["issued_at"], 86400)

        status = self.client.post(
            "/api/v1/invitations/status",
            json={"token": token},
        )
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.get_json()["status"], "active")

        accepted = self.client.post(
            "/api/v1/invitations/accepted",
            json={"token": token},
        )
        self.assertEqual(accepted.status_code, 200, accepted.get_json())
        self.assertEqual(
            self.client.post(
                "/api/v1/invitations/status",
                json={"token": token},
            ).get_json()["status"],
            "accepted",
        )
        row = db.session.scalar(
            select(ManagerInvitation).where(
                ManagerInvitation.invitation_id == payload["invitation_id"]
            )
        )
        self.assertEqual(row.status, "accepted")

        with patch("app._send_manager_invitation") as send_second_email:
            second = self.client.post(
                f"/api/v1/institutions/{institution['id']}/manager-invitations",
                headers=headers,
                json={"email": "replacement.manager@invite.example"},
            )
        self.assertEqual(second.status_code, 201, second.get_json())
        second_token = send_second_email.call_args.args[1].split("#token=", 1)[1]
        revoke = self.client.post(
            f"/api/v1/institutions/{institution['id']}/manager-invitations/"
            f"{second.get_json()['invitation_id']}/revoke",
            headers=headers,
        )
        self.assertEqual(revoke.status_code, 200)
        revoked = self.client.post(
            "/api/v1/invitations/status",
            json={"token": second_token},
        )
        self.assertEqual(revoked.status_code, 410)
        self.assertEqual(revoked.get_json()["status"], "revoked")

        tampered = second_token[:-1] + ("A" if second_token[-1] != "A" else "B")
        invalid = self.client.post(
            "/api/v1/invitations/status",
            json={"token": tampered},
        )
        self.assertEqual(invalid.status_code, 401)

    def test_deployment_credentials_scope_telemetry_and_schema_isolation(self):
        headers = self.login()
        institution = self.client.post("/api/v1/institutions", headers=headers, json={
            "institution_code": "SOUTH-002",
            "name": "South Institute",
            "institution_type": "institute",
            "official_email": "contact@south.example",
        }).get_json()
        deployment = self.client.post("/api/v1/deployments", headers=headers, json={
            "institution_id": institution["id"],
            "installation_id": "south-campus",
            "deployment_type": "self_hosted",
            "telemetry_enabled": False,
        }).get_json()
        token = deployment["heartbeat_credential"]
        heartbeat_headers = {
            "X-Installation-ID": "south-campus",
            "X-Deployment-Token": token,
        }
        no_consent = self.client.post("/api/v1/deployments/heartbeat", headers=heartbeat_headers, json={
            "health_status": "healthy", "database_connected": True,
        })
        self.assertEqual(no_consent.status_code, 403)
        row = db.session.get(
            __import__("models").DeploymentRegistry,
            uuid_value(deployment["deployment"]["id"]),
        )
        row.telemetry_enabled = True
        db.session.commit()
        sent = self.client.post("/api/v1/deployments/heartbeat", headers=heartbeat_headers, json={
            "health_status": "healthy",
            "software_version": "1.0.0",
            "database_connected": True,
            "storage_usage_bytes": 2048,
        })
        self.assertEqual(sent.status_code, 200, sent.get_json())
        secret_leak = self.client.post("/api/v1/deployments/heartbeat", headers=heartbeat_headers, json={
            "health_status": "healthy", "student_records": [],
        })
        self.assertEqual(secret_leak.status_code, 400)
        tables = set(inspect(db.engine).get_table_names())
        self.assertIn("platform_users", tables)
        self.assertNotIn("attendance_records", tables)
        self.assertNotIn("marks", tables)
        self.assertNotIn("users", tables)

    def test_release_artifact_checksum_and_manifest_signature(self):
        headers = self.login()
        response = self.client.post("/api/v1/releases", headers=headers, data={
            "version": "1.2.3",
            "release_notes": "Security maintenance release",
            "compatibility": "{}",
            "is_security_update": "true",
            "requires_migration": "false",
            "artifact": (BytesIO(b"release-binary-test"), "edunexus-1.2.3.zip"),
        }, content_type="multipart/form-data")
        self.assertEqual(response.status_code, 201, response.get_json())
        release = response.get_json()
        published = self.client.post(f"/api/v1/releases/{release['id']}/publish", headers=headers)
        self.assertEqual(published.status_code, 200, published.get_json())
        signed = self.client.get(f"/api/v1/releases/{release['id']}/manifest", headers=headers).get_json()
        canonical = json.dumps(signed["manifest"], sort_keys=True, separators=(",", ":")).encode("utf-8")
        PRIVATE_KEY.public_key().verify(base64.b64decode(signed["signature"]), canonical)
        self.assertEqual(signed["manifest"]["sha256"], hashlib.sha256(b"release-binary-test").hexdigest())

    def test_rbac_and_onboarding_reject_secrets(self):
        headers = self.login()
        self.user.role = "SUPPORT_MANAGER"
        db.session.commit()
        denied = self.client.get("/api/v1/platform-users", headers=headers)
        self.assertEqual(denied.status_code, 403)
        institution = self.client.post("/api/v1/institutions", headers=headers, json={
            "institution_code": "WEST-003",
            "name": "West School",
            "institution_type": "school",
            "official_email": "office@west.example",
        })
        self.assertEqual(institution.status_code, 403)
        self.user.role = "SUPER_MANAGER"
        db.session.commit()
        institution = self.client.post("/api/v1/institutions", headers=headers, json={
            "institution_code": "WEST-004",
            "name": "West School",
            "institution_type": "school",
            "official_email": "office@west.example",
        }).get_json()
        rejected = self.client.put(f"/api/v1/institutions/{institution['id']}/onboarding", headers=headers, json={
            "step": 2, "data": {"database": {"database_uri": "must-not-be-saved"}},
        })
        self.assertEqual(rejected.status_code, 400)

    def test_role_permissions_are_database_backed_and_enforced(self):
        headers = self.login()
        role_list = self.client.get("/api/v1/platform-roles", headers=headers)
        self.assertEqual(role_list.status_code, 200, role_list.get_json())
        support = next(role for role in role_list.get_json() if role["code"] == "SUPPORT_MANAGER")
        changed = self.client.patch("/api/v1/platform-roles", headers=headers, json={
            "code": support["code"],
            "permissions": ["dashboard:read"],
        })
        self.assertEqual(changed.status_code, 200, changed.get_json())
        self.user.role = "SUPPORT_MANAGER"
        db.session.commit()
        denied = self.client.get("/api/v1/support/tickets", headers=headers)
        self.assertEqual(denied.status_code, 403)

    def test_institution_update_approval_and_download_are_deployment_scoped(self):
        headers = self.login()
        institution = self.client.post("/api/v1/institutions", headers=headers, json={
            "institution_code": "UPDATES-01",
            "name": "Update Test Institute",
            "institution_type": "college",
            "official_email": "updates@example.test",
        }).get_json()
        first = self.client.post("/api/v1/deployments", headers=headers, json={
            "institution_id": institution["id"],
            "installation_id": "update-campus-a",
        }).get_json()
        second = self.client.post("/api/v1/deployments", headers=headers, json={
            "institution_id": institution["id"],
            "installation_id": "update-campus-b",
        }).get_json()
        release_response = self.client.post("/api/v1/releases", headers=headers, data={
            "version": "2.0.0",
            "release_notes": "Update flow test",
            "compatibility": "{}",
            "artifact": (BytesIO(b"scoped-update-artifact"), "release.zip"),
        }, content_type="multipart/form-data")
        self.assertEqual(release_response.status_code, 201, release_response.get_json())
        release = release_response.get_json()
        published = self.client.post(f"/api/v1/releases/{release['id']}/publish", headers=headers)
        self.assertEqual(published.status_code, 200)
        created = self.client.post("/api/v1/updates", headers=headers, json={
            "deployment_id": first["deployment"]["id"],
            "release_id": release["id"],
        })
        self.assertEqual(created.status_code, 201, created.get_json())
        job = created.get_json()
        self.assertEqual(job["status"], "pending_institution_approval")
        first_agent = {
            "X-Installation-ID": "update-campus-a",
            "X-Deployment-Token": first["heartbeat_credential"],
        }
        second_agent = {
            "X-Installation-ID": "update-campus-b",
            "X-Deployment-Token": second["heartbeat_credential"],
        }
        poll = self.client.get("/api/v1/update-agent/poll", headers=first_agent)
        self.assertTrue(poll.get_json()["requires_institution_approval"])
        artifact_path = f"/api/v1/update-agent/artifacts/{release['id']}"
        self.assertEqual(self.client.get(artifact_path, headers=first_agent).status_code, 403)
        self.assertEqual(self.client.get(artifact_path, headers=second_agent).status_code, 403)
        approved = self.client.post(f"/api/v1/update-agent/jobs/{job['id']}/approve", headers=first_agent)
        self.assertEqual(approved.status_code, 200, approved.get_json())
        downloaded = self.client.get(artifact_path, headers=first_agent)
        self.assertEqual(downloaded.status_code, 200)
        self.assertEqual(downloaded.data, b"scoped-update-artifact")
        downloaded.close()
        installing = self.client.post(f"/api/v1/update-agent/jobs/{job['id']}/report", headers=first_agent, json={
            "status": "installing",
            "stage": "backup",
            "backup_verified": True,
        })
        self.assertEqual(installing.status_code, 200, installing.get_json())
        succeeded = self.client.post(f"/api/v1/update-agent/jobs/{job['id']}/report", headers=first_agent, json={
            "status": "succeeded",
            "stage": "health_check",
            "health_check": True,
        })
        self.assertEqual(succeeded.status_code, 200, succeeded.get_json())


    def test_platform_artifact_backup_is_encrypted_and_verifiable(self):
        headers = self.login()
        artifact_directory = Path(self.app.config["ARTIFACT_DIRECTORY"])
        artifact_directory.mkdir(parents=True, exist_ok=True)
        (artifact_directory / "release.zip").write_bytes(b"platform-artifact-audit")
        created = self.client.post(
            "/api/v1/platform-backups",
            headers=headers,
            json={"backup_type": "artifacts"},
        )
        self.assertEqual(created.status_code, 201, created.get_json())
        backup_id = created.get_json()["id"]
        verify = self.client.get(
            f"/api/v1/platform-backups/{backup_id}/verify",
            headers=headers,
        )
        self.assertEqual(verify.status_code, 200, verify.get_json())
        self.assertTrue(verify.get_json()["valid"])
        self.assertGreater(verify.get_json()["size_bytes"], 0)


if __name__ == "__main__":
    unittest.main()
