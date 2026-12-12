"""Opt-in integration tests for an explicitly configured disposable PostgreSQL DB."""

import os
import base64
import json
import tempfile
import tarfile
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4
from io import BytesIO
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

RUN_POSTGRES_TESTS = os.environ.get("RUN_POSTGRES_INTEGRATION_TESTS") == "1"
POSTGRES_TEST_URL = os.environ.get("TEST_DATABASE_URL")

if RUN_POSTGRES_TESTS:
    if not POSTGRES_TEST_URL:
        raise RuntimeError(
            "RUN_POSTGRES_INTEGRATION_TESTS=1 requires an explicit TEST_DATABASE_URL."
        )
    test_url = make_url(POSTGRES_TEST_URL)
    if test_url.get_backend_name() != "postgresql":
        raise RuntimeError(
            "PostgreSQL integration tests require a PostgreSQL URL; SQLite is not accepted."
        )
    if not test_url.database or "test" not in test_url.database.lower():
        raise RuntimeError(
            "TEST_DATABASE_URL must name a disposable database containing 'test'."
        )

    with patch.dict(
        os.environ,
        {"DATABASE_BACKEND": "postgres", "FLASK_ENV": "testing"},
    ):
        from app import create_app

    from extensions import bcrypt, db
    from models.relational import (
        AcademicPeriod,
        BackupRecord,
        Course,
        DirectMessage,
        Enrollment,
        FeePayment,
        FeeStructure,
        FeeInstallment,
        ScholarshipConcession,
        Organization,
        OrganizationalUnit,
        PasswordResetToken,
        StudentFeeAssignment,
        TeacherAssignment,
        User,
    )
    from services.postgres_backup import (
        apply_backup_retention,
        create_file_backup,
        create_postgres_backup,
        restore_file_backup,
        restore_postgres_backup,
    )
    from services.account_lifecycle import issue_activation_token
    from services.institutional_mfa import encrypt_secret, totp
    from services.auth_service import issue_tokens


@unittest.skipUnless(
    RUN_POSTGRES_TESTS,
    "Set RUN_POSTGRES_INTEGRATION_TESTS=1 and TEST_DATABASE_URL to run real PostgreSQL tests.",
)
class PostgreSQLIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app(
            {
                "TESTING": True,
                "DATABASE_BACKEND": "postgres",
                "SQLALCHEMY_DATABASE_URI": POSTGRES_TEST_URL,
                "POSTGRES_BACKUP_TIMEOUT": 120,
                "POSTGRES_RESTORE_TIMEOUT": 120,
                "INSTITUTION_MFA_ENCRYPTION_KEY": Fernet.generate_key().decode("ascii"),
            }
        )
        cls.app_context = cls.app.app_context()
        cls.app_context.push()
        if db.engine.dialect.name != "postgresql":
            raise RuntimeError("Integration tests must connect to PostgreSQL.")
        with db.engine.connect() as connection:
            if connection.execute(
                text("SELECT to_regclass('public.alembic_version')")
            ).scalar_one() is None:
                raise RuntimeError(
                    "Database migrations must be applied before integration tests."
                )

    @classmethod
    def tearDownClass(cls):
        db.session.remove()
        db.engine.dispose()
        cls.app_context.pop()

    def _activate_imported_account(self, client, user):
        token = issue_activation_token(user)
        db.session.commit()
        response = client.post(
            "/auth/account/activate",
            json={
                "token": token,
                "password": "PostgreSQL-Activated-Account-Password",
            },
        )
        self.assertEqual(response.status_code, 200, response.get_json())

    def test_role_authentication_session_revocation_and_transaction_rollback(self):
        marker = uuid4().hex
        password = "Postgres-integration-test-password"
        password_hash = bcrypt.generate_password_hash(password)
        if isinstance(password_hash, bytes):
            password_hash = password_hash.decode("utf-8")
        role_users = [
            User(
                public_id=f"{role.upper()}-{marker}",
                email=f"{role.lower()}-{marker}@example.invalid",
                password_hash=password_hash,
                full_name=f"Integration {role}",
                role=role,
                is_active=True,
                mfa_secret_encrypted=(
                    encrypt_secret("JBSWY3DPEHPK3PXP")
                    if role == "Manager"
                    else None
                ),
                mfa_enabled=role == "Manager",
            )
            for role in ("Manager", "Admin", "Teacher", "Student", "Librarian")
        ]
        db.session.add_all(role_users)
        db.session.commit()
        try:
            client = self.app.test_client()
            for user in role_users:
                response = client.post(
                    "/auth/login",
                    json={
                        "email": user.email,
                        "password": password,
                        **(
                            {"totp_code": totp("JBSWY3DPEHPK3PXP")}
                            if user.role == "Manager"
                            else {}
                        ),
                    },
                )
                self.assertEqual(response.status_code, 200, response.get_json())
                payload = response.get_json()
                self.assertEqual(payload["user"]["role"], user.role)
                profile = client.get(
                    "/auth/me",
                    headers={
                        "Authorization": f"Bearer {payload['access_token']}"
                    },
                )
                self.assertEqual(profile.status_code, 200, profile.get_json())
                self.assertEqual(profile.get_json()["email"], user.email)
                logout = client.post(
                    "/auth/logout",
                    headers={
                        "Authorization": f"Bearer {payload['access_token']}"
                    },
                )
                self.assertEqual(logout.status_code, 200, logout.get_json())
                self.assertEqual(
                    client.get(
                        "/auth/me",
                        headers={
                            "Authorization": f"Bearer {payload['access_token']}"
                        },
                    ).status_code,
                    401,
                )

            duplicate = User(
                public_id=f"DUPLICATE-{marker}",
                email=role_users[0].email,
                password_hash=password_hash,
                full_name="Duplicate integration record",
                role="Student",
            )
            db.session.add(duplicate)
            with self.assertRaises(IntegrityError):
                db.session.commit()
            db.session.rollback()
            self.assertEqual(
                User.query.filter_by(email=role_users[0].email).count(),
                1,
            )
        finally:
            for user in role_users:
                db.session.delete(user)
            db.session.commit()

    @patch("services.account_lifecycle.send_account_action_email")
    def test_manager_department_and_admin_workflows(self, _send_email):
        marker = uuid4().hex
        password = "Postgres-manager-integration-password"
        password_hash = bcrypt.generate_password_hash(password)
        if isinstance(password_hash, bytes):
            password_hash = password_hash.decode("utf-8")
        organization = Organization(
            name=f"Integration Institute {marker[:8]}",
            slug=f"integration-{marker}",
            institution_type="college",
            status="active",
        )
        db.session.add(organization)
        db.session.flush()
        manager = User(
            organization_id=organization.id,
            public_id=f"MANAGER-{marker}",
            email=f"manager-{marker}@example.invalid",
            password_hash=password_hash,
            full_name="PostgreSQL Integration Manager",
            role="Manager",
            is_active=True,
            mfa_secret_encrypted=encrypt_secret("JBSWY3DPEHPK3PXP"),
            mfa_enabled=True,
        )
        db.session.add(manager)
        db.session.commit()

        client = self.app.test_client()
        headers = {}
        department_id = None
        admin_id = None
        period_id = None
        try:
            login = client.post(
                "/auth/login",
                json={
                    "email": manager.email,
                    "password": password,
                    "totp_code": totp("JBSWY3DPEHPK3PXP"),
                },
            )
            self.assertEqual(login.status_code, 200, login.get_json())
            headers = {
                "Authorization": f"Bearer {login.get_json()['access_token']}"
            }
            department = client.post(
                "/manager/create-department",
                headers=headers,
                json={"name": "Integration Engineering"},
            )
            self.assertEqual(department.status_code, 201, department.get_json())
            department_key = department.get_json()["department_key"]
            department_record = db.session.execute(
                text(
                    "SELECT id FROM organizational_units "
                    "WHERE organization_id = :organization_id AND code = :code"
                ),
                {"organization_id": organization.id, "code": department_key},
            ).scalar_one()
            department_id = department_record

            period = client.post(
                "/manager/create-year-sem",
                headers=headers,
                json={
                    "department_key": department_key,
                    "name": "Integration Year 1",
                    "type": "year",
                    "start_month": 8,
                    "end_month": 5,
                },
            )
            self.assertEqual(period.status_code, 201, period.get_json())
            period_id = period.get_json()["data"]["_id"]

            admin = client.post(
                "/manager/create-admin",
                headers=headers,
                json={
                    "full_name": "Integration Admin",
                    "email": f"admin-{marker}@example.invalid",
                },
            )
            self.assertEqual(admin.status_code, 201, admin.get_json())
            admin_id = admin.get_json()["admin"]["id"]
            assigned = client.post(
                "/manager/assign-admin",
                headers=headers,
                json={"admin_id": admin_id, "department_key": department_key},
            )
            self.assertEqual(assigned.status_code, 200, assigned.get_json())
            admins = client.get("/manager/admins", headers=headers)
            self.assertEqual(admins.status_code, 200, admins.get_json())
            self.assertEqual(
                admins.get_json()["admins"][0]["department_key"],
                department_key,
            )
            updated = client.put(
                "/manager/update-admin",
                headers=headers,
                json={"admin_id": admin_id, "full_name": "Updated Integration Admin"},
            )
            self.assertEqual(updated.status_code, 200, updated.get_json())
        finally:
            if admin_id:
                client.post(
                    "/manager/remove-admin-assignment",
                    headers=headers,
                    json={"admin_id": admin_id},
                )
                db.session.execute(
                    text(
                        "DELETE FROM users WHERE organization_id = :organization_id "
                        "AND public_id = :public_id"
                    ),
                    {"organization_id": organization.id, "public_id": admin_id},
                )
            if period_id:
                db.session.execute(
                    text(
                        "DELETE FROM academic_periods WHERE organization_id = "
                        ":organization_id AND id = CAST(:period_id AS UUID)"
                    ),
                    {
                        "organization_id": organization.id,
                        "period_id": period_id,
                    },
                )
            if department_id:
                db.session.execute(
                    text(
                        "DELETE FROM organizational_units WHERE id = :department_id"
                    ),
                    {"department_id": department_id},
                )
            if headers:
                client.post("/auth/logout", headers=headers)
            db.session.execute(
                text("DELETE FROM audit_events WHERE organization_id = :organization_id"),
                {"organization_id": organization.id},
            )
            db.session.execute(
                text("DELETE FROM users WHERE organization_id = :organization_id"),
                {"organization_id": organization.id},
            )
            db.session.commit()
            db.session.delete(organization)
            db.session.commit()

    def test_signed_manager_invitation_acceptance_and_mfa(self):
        private_key = Ed25519PrivateKey.generate()
        marker = uuid4().hex
        institution_id = f"integration-institution-{marker}"
        with tempfile.TemporaryDirectory(
            prefix="edunexus-manager-invitation-"
        ) as directory:
            public_key_path = Path(directory) / "manager-public.pem"
            public_key_path.write_bytes(
                private_key.public_key().public_bytes(
                    serialization.Encoding.PEM,
                    serialization.PublicFormat.SubjectPublicKeyInfo,
                )
            )
            self.app.config.update(
                INSTITUTION_ID=institution_id,
                MANAGER_INVITATION_SIGNING_PUBLIC_KEY_FILE=str(public_key_path),
                CONTROL_PLANE_URL=None,
            )
            now = int(datetime.utcnow().timestamp())
            payload = {
                "aud": "edunexus:first-manager",
                "invitation_id": f"invitation-{marker}",
                "institution_id": institution_id,
                "institution_name": "PostgreSQL Invitation Institute",
                "institution_slug": f"invitation-{marker}",
                "institution_type": "college",
                "email": f"manager-{marker}@example.invalid",
                "issued_at": now,
                "expires_at": now + 86400,
                "nonce": marker,
            }
            payload_bytes = json.dumps(
                payload,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
            token = ".".join(
                (
                    base64.urlsafe_b64encode(payload_bytes).rstrip(b"=").decode(),
                    base64.urlsafe_b64encode(
                        private_key.sign(payload_bytes)
                    ).rstrip(b"=").decode(),
                )
            )
            client = self.app.test_client()
            accepted = client.post(
                "/auth/invitations/accept",
                json={
                    "invitation": token,
                    "full_name": "PostgreSQL First Manager",
                    "password": "Manager-integration-password",
                },
            )
            self.assertEqual(accepted.status_code, 201, accepted.get_json())
            manager = User.query.filter_by(
                email=payload["email"],
                organization_id=Organization.query.filter_by(
                    slug=payload["institution_slug"]
                ).one().id,
            ).one()
            organization = Organization.query.filter_by(
                slug=payload["institution_slug"]
            ).one()
            self.assertEqual(manager.role, "Manager")
            self.assertEqual(manager.organization_id, organization.id)
            enrollment = accepted.get_json()["mfa_setup"]
            confirmed = client.post(
                "/auth/mfa/confirm",
                json={
                    "email": manager.email,
                    "password": "Manager-integration-password",
                    "totp_code": totp(enrollment["secret"]),
                },
            )
            self.assertEqual(confirmed.status_code, 200, confirmed.get_json())
            login = client.post(
                "/auth/login",
                json={
                    "email": manager.email,
                    "password": "Manager-integration-password",
                    "totp_code": totp(enrollment["secret"]),
                },
            )
            self.assertEqual(login.status_code, 200, login.get_json())
            self.assertTrue(manager.mfa_enabled)
            recovery_login = client.post(
                "/auth/login",
                json={
                    "email": manager.email,
                    "password": "Manager-integration-password",
                    "recovery_code": enrollment["recovery_codes"][0],
                },
            )
            self.assertEqual(
                recovery_login.status_code,
                200,
                recovery_login.get_json(),
            )
            recovery_replay = client.post(
                "/auth/login",
                json={
                    "email": manager.email,
                    "password": "Manager-integration-password",
                    "recovery_code": enrollment["recovery_codes"][0],
                },
            )
            self.assertEqual(recovery_replay.status_code, 401)
            replay = client.post(
                "/auth/invitations/accept",
                json={
                    "invitation": token,
                    "full_name": "PostgreSQL First Manager",
                    "password": "Manager-integration-password",
                },
            )
            self.assertEqual(replay.status_code, 409, replay.get_json())

    def test_teacher_attendance_and_marks_crud(self):
        marker = uuid4().hex
        password = "Postgres-teacher-integration-password"
        password_hash = bcrypt.generate_password_hash(password)
        if isinstance(password_hash, bytes):
            password_hash = password_hash.decode("utf-8")
        organization = Organization(
            name=f"Teacher Integration Institute {marker[:8]}",
            slug=f"teacher-integration-{marker}",
            institution_type="college",
            status="active",
        )
        db.session.add(organization)
        db.session.flush()
        department = OrganizationalUnit(
            organization_id=organization.id,
            unit_type="department",
            name="Teacher Integration Science",
            code=f"SCI-{marker[:8]}",
        )
        db.session.add(department)
        db.session.flush()
        period = AcademicPeriod(
            organization_id=organization.id,
            department_id=department.id,
            name=f"Integration {marker[:8]}",
            period_type="year",
        )
        teacher = User(
            organization_id=organization.id,
            public_id=f"TEACHER-{marker}",
            email=f"teacher-{marker}@example.invalid",
            password_hash=password_hash,
            full_name="PostgreSQL Integration Teacher",
            role="Teacher",
            is_active=True,
        )
        student = User(
            organization_id=organization.id,
            public_id=f"STUDENT-{marker}",
            email=f"student-{marker}@example.invalid",
            password_hash=password_hash,
            full_name="PostgreSQL Integration Student",
            role="Student",
            is_active=True,
        )
        db.session.add_all([period, teacher, student])
        db.session.flush()
        course = Course(
            organization_id=organization.id,
            department_id=department.id,
            academic_period_id=period.id,
            code=f"COURSE-{marker[:8]}",
            name="Integration Science",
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

        client = self.app.test_client()
        headers = {}
        try:
            login = client.post(
                "/auth/login",
                json={"email": teacher.email, "password": password},
            )
            self.assertEqual(login.status_code, 200, login.get_json())
            headers = {
                "Authorization": f"Bearer {login.get_json()['access_token']}"
            }
            teacher_courses = client.get("/teacher/my-courses", headers=headers)
            self.assertEqual(
                teacher_courses.status_code,
                200,
                teacher_courses.get_json(),
            )
            self.assertEqual(
                teacher_courses.get_json()[0]["course_id"],
                course.code,
            )
            course_students = client.get(
                f"/teacher/course-students/{course.code}",
                headers=headers,
            )
            self.assertEqual(
                course_students.status_code,
                200,
                course_students.get_json(),
            )
            self.assertEqual(
                client.get("/teacher/all-students", headers=headers).status_code,
                200,
            )
            attendance = client.post(
                "/teacher/attendance/mark",
                headers=headers,
                json={
                    "course_id": course.code,
                    "student_id": student.public_id,
                    "date": "2026-03-05",
                    "period": 1,
                    "status": "Present",
                },
            )
            self.assertEqual(attendance.status_code, 201, attendance.get_json())
            records = client.get(
                f"/teacher/attendance/view?course_id={course.code}",
                headers=headers,
            )
            self.assertEqual(records.status_code, 200, records.get_json())
            update_attendance = client.put(
                "/teacher/attendance/update",
                headers=headers,
                json={
                    "attendance_id": records.get_json()["records"][0]["attendance_id"],
                    "status": "Late",
                },
            )
            self.assertEqual(
                update_attendance.status_code,
                200,
                update_attendance.get_json(),
            )
            dashboard = client.get("/teacher/dashboard", headers=headers)
            self.assertEqual(dashboard.status_code, 200, dashboard.get_json())
            self.assertEqual(dashboard.get_json()["dashboard"]["total_students"], 1)
            analytics = client.get("/teacher/analytics/overview", headers=headers)
            self.assertEqual(analytics.status_code, 200, analytics.get_json())
            attendance_export = client.get(
                f"/teacher/attendance/export?course_id={course.code}",
                headers=headers,
            )
            self.assertEqual(attendance_export.status_code, 200)
            self.assertEqual(attendance_export.mimetype, "application/pdf")
            announcement = client.post(
                "/teacher/announcement",
                headers=headers,
                json={
                    "course_id": course.code,
                    "title": "Integration Notice",
                    "content": "Review the course material.",
                },
            )
            self.assertEqual(announcement.status_code, 201, announcement.get_json())
            self.assertEqual(
                client.get("/teacher/announcements", headers=headers).status_code,
                200,
            )
            with tempfile.TemporaryDirectory(
                prefix="edunexus-pg-resource-"
            ) as directory:
                with patch("routes.teacher_routes.UPLOAD_FOLDER", directory):
                    upload = client.post(
                        "/teacher/upload-resource",
                        headers=headers,
                        data={
                            "course_id": course.code,
                            "resource_type": "notes",
                            "title": "Integration handout",
                            "file": (BytesIO(b"PostgreSQL resource"), "notes.pdf"),
                        },
                        content_type="multipart/form-data",
                    )
                    self.assertEqual(upload.status_code, 201, upload.get_json())
                    file_id = upload.get_json()["data"]["file_id"]
                    resources = client.get("/teacher/resources", headers=headers)
                    self.assertEqual(resources.status_code, 200, resources.get_json())
                    downloaded = client.get(
                        f"/teacher/download-resource/{file_id}",
                        headers=headers,
                    )
                    self.assertEqual(downloaded.status_code, 200)
                    downloaded.close()
                    student_login = client.post(
                        "/auth/login",
                        json={
                            "email": student.email,
                            "password": password,
                        },
                    )
                    self.assertEqual(
                        student_login.status_code,
                        200,
                        student_login.get_json(),
                    )
                    student_headers = {
                        "Authorization": (
                            f"Bearer {student_login.get_json()['access_token']}"
                        )
                    }
                    student_download = client.get(
                        f"/student/download-material/{file_id}",
                        headers=student_headers,
                    )
                    self.assertEqual(
                        student_download.status_code,
                        200,
                        student_download.get_json(),
                    )
                    self.assertEqual(
                        student_download.get_data(),
                        b"PostgreSQL resource",
                    )
                    student_download.close()
                    removed = client.delete(
                        f"/teacher/resource/{file_id}",
                        headers=headers,
                    )
                    self.assertEqual(removed.status_code, 200, removed.get_json())
            marks = client.post(
                "/teacher/marks/add",
                headers=headers,
                json={
                    "course_id": course.code,
                    "student_id": student.public_id,
                    "assessment": "Quiz",
                    "marks_obtained": 17,
                    "total_marks": 20,
                },
            )
            self.assertEqual(marks.status_code, 201, marks.get_json())
            mark_id = db.session.execute(
                text(
                    "SELECT marks.id FROM marks "
                    "JOIN assessments ON assessments.id = marks.assessment_id "
                    "WHERE marks.organization_id = :organization_id "
                    "AND assessments.course_id = :course_id"
                ),
                {
                    "organization_id": organization.id,
                    "course_id": course.id,
                },
            ).scalar_one()
            update_marks = client.put(
                "/teacher/marks/update",
                headers=headers,
                json={
                    "marks_id": str(mark_id),
                    "marks_obtained": 19,
                    "total_marks": 20,
                },
            )
            self.assertEqual(update_marks.status_code, 200, update_marks.get_json())
            db.session.execute(
                text(
                    "UPDATE assessments SET status = 'published', "
                    "published_at = now() "
                    "WHERE organization_id = :organization_id "
                    "AND course_id = :course_id"
                ),
                {
                    "organization_id": organization.id,
                    "course_id": course.id,
                },
            )
            db.session.commit()
            performance = client.get(
                f"/teacher/student/{student.public_id}/performance?course_id={course.code}",
                headers=headers,
            )
            self.assertEqual(performance.status_code, 200, performance.get_json())
            sent = client.post(
                "/teacher/send-message",
                headers=headers,
                json={
                    "recipient_type": "student",
                    "recipient_id": student.public_id,
                    "subject": "Integration",
                    "content": "Please review the material.",
                },
            )
            self.assertEqual(sent.status_code, 201, sent.get_json())
            self.assertEqual(
                client.get("/teacher/messages/sent", headers=headers).status_code,
                200,
            )
            db.session.add(
                DirectMessage(
                    organization_id=organization.id,
                    sender_id=student.id,
                    receiver_id=teacher.id,
                    subject="Question",
                    content="Please clarify the lesson.",
                )
            )
            db.session.commit()
            inbox = client.get("/teacher/messages/inbox", headers=headers)
            self.assertEqual(inbox.status_code, 200, inbox.get_json())
            read_message = client.get(
                f"/teacher/messages/{inbox.get_json()[0]['message_id']}",
                headers=headers,
            )
            self.assertEqual(read_message.status_code, 200, read_message.get_json())
            self.assertTrue(read_message.get_json()["is_read"])

            student_login = client.post(
                "/auth/login",
                json={"email": student.email, "password": password},
            )
            self.assertEqual(student_login.status_code, 200, student_login.get_json())
            student_headers = {
                "Authorization": (
                    f"Bearer {student_login.get_json()['access_token']}"
                )
            }
            profile = client.get("/student/profile", headers=student_headers)
            self.assertEqual(profile.status_code, 200, profile.get_json())
            self.assertEqual(profile.get_json()["user_id"], student.public_id)
            student_dashboard = client.get(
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
            student_courses = client.get(
                "/student/my-courses",
                headers=student_headers,
            )
            self.assertEqual(
                student_courses.status_code,
                200,
                student_courses.get_json(),
            )
            self.assertEqual(
                student_courses.get_json()["courses"][0]["course_id"],
                course.code,
            )
            student_teachers = client.get(
                "/student/my-teachers",
                headers=student_headers,
            )
            self.assertEqual(
                student_teachers.status_code,
                200,
                student_teachers.get_json(),
            )
            self.assertEqual(
                student_teachers.get_json()[0]["teacher_id"],
                teacher.public_id,
            )
            student_attendance = client.get(
                f"/student/attendance/view?course_id={course.code}",
                headers=student_headers,
            )
            self.assertEqual(
                student_attendance.status_code,
                200,
                student_attendance.get_json(),
            )
            self.assertEqual(
                student_attendance.get_json()["records"][0]["status"],
                "late",
            )
            student_marks = client.get(
                f"/student/marks/view?course_id={course.code}",
                headers=student_headers,
            )
            self.assertEqual(student_marks.status_code, 200, student_marks.get_json())
            self.assertEqual(student_marks.get_json()["marks"][0]["percentage"], 95.0)
            student_marks_summary = client.get(
                "/student/marks",
                headers=student_headers,
            )
            self.assertEqual(
                student_marks_summary.status_code,
                200,
                student_marks_summary.get_json(),
            )
            student_analytics = client.get(
                f"/student/analytics/performance?course_id={course.code}",
                headers=student_headers,
            )
            self.assertEqual(
                student_analytics.status_code,
                200,
                student_analytics.get_json(),
            )
            student_report = client.get(
                "/student/report/download",
                headers=student_headers,
            )
            self.assertEqual(student_report.status_code, 200)
            self.assertEqual(student_report.mimetype, "application/pdf")
            student_announcements = client.get(
                "/student/announcements",
                headers=student_headers,
            )
            self.assertEqual(
                student_announcements.status_code,
                200,
                student_announcements.get_json(),
            )
            self.assertEqual(
                len(student_announcements.get_json()["announcements"]),
                1,
            )
            profile_update = client.post(
                "/student/profile/request-update",
                headers=student_headers,
                json={"updated_fields": {"phone": "555-0123"}},
            )
            self.assertEqual(
                profile_update.status_code,
                201,
                profile_update.get_json(),
            )
            profile_requests = client.get(
                "/student/profile/update-requests",
                headers=student_headers,
            )
            self.assertEqual(
                profile_requests.status_code,
                200,
                profile_requests.get_json(),
            )
            self.assertEqual(
                profile_requests.get_json()["requests"][0]["status"],
                "Pending",
            )
            student_inbox = client.get(
                "/student/messages/inbox",
                headers=student_headers,
            )
            self.assertEqual(student_inbox.status_code, 200, student_inbox.get_json())
            self.assertFalse(student_inbox.get_json()[0]["is_read"])
            student_message = client.get(
                f"/student/messages/{student_inbox.get_json()[0]['message_id']}",
                headers=student_headers,
            )
            self.assertEqual(
                student_message.status_code,
                200,
                student_message.get_json(),
            )
            self.assertTrue(student_message.get_json()["is_read"])
            student_sent = client.get(
                "/student/messages/sent",
                headers=student_headers,
            )
            self.assertEqual(student_sent.status_code, 200, student_sent.get_json())
            self.assertEqual(
                student_sent.get_json()[0]["subject"],
                "Question",
            )
            previous_upload_folder = self.app.config["UPLOAD_FOLDER"]
            with tempfile.TemporaryDirectory(
                prefix="edunexus-pg-profile-"
            ) as upload_folder:
                try:
                    self.app.config["UPLOAD_FOLDER"] = upload_folder
                    profile_picture = client.post(
                        "/student/profile/upload-picture",
                        headers=student_headers,
                        data={
                            "file": (
                                BytesIO(b"PostgreSQL profile image"),
                                "profile.png",
                            )
                        },
                        content_type="multipart/form-data",
                    )
                    self.assertEqual(
                        profile_picture.status_code,
                        200,
                        profile_picture.get_json(),
                    )
                finally:
                    self.app.config["UPLOAD_FOLDER"] = previous_upload_folder
            bulk_attendance = client.post(
                "/teacher/attendance/bulk",
                headers=headers,
                json={
                    "records": [
                        {
                            "course_id": course.code,
                            "student_id": student.public_id,
                            "date": "2026-03-06",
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
            bulk_marks = client.post(
                "/teacher/marks/bulk",
                headers=headers,
                json={
                    "records": [
                        {
                            "course_id": course.code,
                            "student_id": student.public_id,
                            "assessment": "Final",
                            "marks_obtained": 85,
                            "total_marks": 100,
                        }
                    ]
                },
            )
            self.assertEqual(bulk_marks.status_code, 201, bulk_marks.get_json())
            self.assertEqual(bulk_marks.get_json()["data"]["inserted"], 1)
            if student_headers:
                client.post("/auth/logout", headers=student_headers)
        finally:
            if headers:
                client.post("/auth/logout", headers=headers)
            for table in (
                "audit_events",
                "direct_messages",
                "learning_resources",
                "attendance_records",
                "marks",
                "assessments",
                "enrollments",
                "teacher_assignments",
                "courses",
                "academic_periods",
                "organizational_units",
                "users",
            ):
                db.session.execute(
                    text(f"DELETE FROM {table} WHERE organization_id = :organization_id"),
                    {"organization_id": organization.id},
                )
            db.session.commit()
            db.session.delete(organization)
            db.session.commit()

    @patch("services.account_lifecycle.send_account_action_email")
    def test_admin_course_and_teacher_assignment_workflows(self, _send_email):
        marker = uuid4().hex
        password = "Postgres-admin-integration-password"
        password_hash = bcrypt.generate_password_hash(password)
        if isinstance(password_hash, bytes):
            password_hash = password_hash.decode("utf-8")
        organization = Organization(
            name=f"Admin Integration Institute {marker[:8]}",
            slug=f"admin-integration-{marker}",
            institution_type="college",
            status="active",
        )
        db.session.add(organization)
        db.session.flush()
        department = OrganizationalUnit(
            organization_id=organization.id,
            unit_type="department",
            name="Admin Integration Engineering",
            code=f"ENG-{marker[:8]}",
        )
        db.session.add(department)
        db.session.flush()
        admin = User(
            organization_id=organization.id,
            department_id=department.id,
            public_id=f"ADMIN-{marker}",
            email=f"admin-{marker}@example.invalid",
            password_hash=password_hash,
            full_name="PostgreSQL Integration Admin",
            role="Admin",
            is_active=True,
        )
        manager_password = f"PostgreSQL-Manager-{marker}"
        manager_hash = bcrypt.generate_password_hash(manager_password)
        if isinstance(manager_hash, bytes):
            manager_hash = manager_hash.decode("utf-8")
        manager_mfa_secret = "JBSWY3DPEHPK3PXP"
        manager = User(
            organization_id=organization.id,
            public_id=f"MANAGER-{marker}",
            email=f"manager-{marker}@example.invalid",
            password_hash=manager_hash,
            full_name="PostgreSQL Integration Manager",
            role="Manager",
            is_active=True,
            mfa_enabled=True,
            mfa_secret_encrypted=encrypt_secret(manager_mfa_secret),
        )
        db.session.add_all([admin, manager])
        db.session.commit()
        client = self.app.test_client()
        headers = {}
        manager_headers = {}
        try:
            login = client.post(
                "/auth/login",
                json={"email": admin.email, "password": password},
            )
            self.assertEqual(login.status_code, 200, login.get_json())
            headers = {
                "Authorization": f"Bearer {login.get_json()['access_token']}"
            }
            manager_login = client.post(
                "/auth/login",
                json={
                    "email": manager.email,
                    "password": manager_password,
                    "totp_code": totp(manager_mfa_secret),
                },
            )
            self.assertEqual(
                manager_login.status_code,
                200,
                manager_login.get_json(),
            )
            manager_headers = {
                "Authorization": (
                    f"Bearer {manager_login.get_json()['access_token']}"
                )
            }
            department_key = department.code
            denied_teacher = client.post(
                "/admin/create-teacher",
                headers=headers,
                json={
                    "full_name": "Unauthorized Integration Teacher",
                    "email": f"denied-teacher-{marker}@example.invalid",
                    "password": password,
                    "department_key": department_key,
                },
            )
            self.assertEqual(denied_teacher.status_code, 403)
            created_teacher = client.post(
                "/admin/create-teacher",
                headers=manager_headers,
                json={
                    "full_name": "PostgreSQL Assigned Teacher",
                    "email": f"assigned-teacher-{marker}@example.invalid",
                    "department_key": department_key,
                },
            )
            self.assertEqual(
                created_teacher.status_code,
                201,
                created_teacher.get_json(),
            )
            teacher_id = created_teacher.get_json()["teacher"]["teacher_id"]
            teacher_user = User.query.filter_by(
                organization_id=organization.id,
                public_id=teacher_id,
                role="Teacher",
            ).one()
            self._activate_imported_account(client, teacher_user)
            teachers = client.get("/admin/teachers", headers=headers)
            self.assertEqual(teachers.status_code, 200, teachers.get_json())
            self.assertEqual(teachers.get_json()[0]["user_id"], teacher_id)
            librarian = client.post(
                "/manager/create-librarian",
                headers=manager_headers,
                json={
                    "full_name": "PostgreSQL Created Librarian",
                    "email": f"librarian-{marker}@example.invalid",
                    "department_key": department_key,
                },
            )
            self.assertEqual(librarian.status_code, 201, librarian.get_json())
            admin_message = client.post(
                "/admin/messages/send",
                headers=headers,
                json={
                    "to_user_id": teacher_id,
                    "subject": "Integration update",
                    "body": "Please review the new course schedule.",
                },
            )
            self.assertEqual(
                admin_message.status_code,
                201,
                admin_message.get_json(),
            )
            admin_inbox = client.get("/admin/messages/inbox", headers=headers)
            self.assertEqual(admin_inbox.status_code, 200, admin_inbox.get_json())
            self.assertEqual(
                admin_inbox.get_json()["messages"][0]["direction"],
                "sent",
            )
            dashboard = client.get("/admin/dashboard", headers=headers)
            self.assertEqual(dashboard.status_code, 200, dashboard.get_json())
            period = client.post(
                "/admin/create-year-sem",
                headers=headers,
                json={"name": "Integration 2026", "type": "year"},
            )
            self.assertEqual(period.status_code, 201, period.get_json())
            duplicate_period = client.post(
                "/admin/create-year-sem",
                headers=headers,
                json={"name": "Integration 2026", "type": "year"},
            )
            self.assertEqual(duplicate_period.status_code, 409)
            course = client.post(
                "/admin/create-course",
                headers=headers,
                json={
                    "course_name": "Integration Computer Science",
                    "year_sem_name": "Integration 2026",
                },
            )
            self.assertEqual(course.status_code, 201, course.get_json())
            course_id = course.get_json()["course"]["course_id"]
            courses = client.get("/admin/courses", headers=headers)
            self.assertEqual(courses.status_code, 200, courses.get_json())
            self.assertEqual(courses.get_json()["courses"][0]["course_id"], course_id)
            academic_period = AcademicPeriod.query.filter_by(
                organization_id=organization.id,
                name="Integration 2026",
            ).one()
            student = client.post(
                "/admin/create-student",
                headers=manager_headers,
                json={
                    "full_name": "PostgreSQL Created Student",
                    "email": f"created-student-{marker}@example.invalid",
                    "department_key": department_key,
                    "year_sem_id": str(academic_period.id),
                },
            )
            self.assertEqual(student.status_code, 201, student.get_json())
            created_student = User.query.filter_by(
                organization_id=organization.id,
                public_id=student.get_json()["student"]["user_id"],
                role="Student",
            ).one()
            self._activate_imported_account(client, created_student)
            listed_students = client.get("/admin/students", headers=headers)
            self.assertEqual(
                listed_students.status_code,
                200,
                listed_students.get_json(),
            )
            self.assertEqual(len(listed_students.get_json()["students"]), 1)
            student_id = student.get_json()["student"]["user_id"]
            next_period_response = client.post(
                "/admin/create-year-sem",
                headers=headers,
                json={"name": "Integration 2027", "type": "year"},
            )
            self.assertEqual(
                next_period_response.status_code,
                201,
                next_period_response.get_json(),
            )
            next_course = client.post(
                "/admin/create-course",
                headers=headers,
                json={
                    "course_name": "Integration Advanced Science",
                    "year_sem_name": "Integration 2027",
                },
            )
            self.assertEqual(next_course.status_code, 201, next_course.get_json())
            next_period = AcademicPeriod.query.filter_by(
                organization_id=organization.id,
                name="Integration 2027",
            ).one()
            promoted = client.post(
                "/admin/promote-students",
                headers=headers,
                json={
                    "ids": [student_id],
                    "target_year_sem_id": str(next_period.id),
                },
            )
            self.assertEqual(promoted.status_code, 200, promoted.get_json())
            self.assertEqual(promoted.get_json()["promoted_count"], 1)
            self.assertEqual(
                User.query.filter_by(
                    organization_id=organization.id,
                    public_id=student_id,
                ).one().profile["academic_period_id"],
                str(next_period.id),
            )
            admin_report = client.get("/admin/reports/export", headers=headers)
            self.assertEqual(admin_report.status_code, 200)
            self.assertEqual(admin_report.mimetype, "application/pdf")
            student_login = client.post(
                "/auth/login",
                json={
                    "email": f"created-student-{marker}@example.invalid",
                    "password": "PostgreSQL-Activated-Account-Password",
                },
            )
            self.assertEqual(student_login.status_code, 200, student_login.get_json())
            student_headers = {
                "Authorization": (
                    f"Bearer {student_login.get_json()['access_token']}"
                )
            }
            update_request = client.post(
                "/student/profile/request-update",
                headers=student_headers,
                json={
                    "updated_fields": {
                        "full_name": "PostgreSQL Approved Student",
                        "phone": "555-0124",
                    }
                },
            )
            self.assertEqual(
                update_request.status_code,
                201,
                update_request.get_json(),
            )
            listed_requests = client.get(
                "/admin/update-requests",
                headers=headers,
            )
            self.assertEqual(
                listed_requests.status_code,
                200,
                listed_requests.get_json(),
            )
            approved = client.post(
                "/admin/approve-request",
                headers=headers,
                json={"request_id": update_request.get_json()["request_id"]},
            )
            self.assertEqual(approved.status_code, 200, approved.get_json())
            relational_student = User.query.filter_by(
                organization_id=organization.id,
                public_id=student_id,
            ).one()
            self.assertEqual(
                relational_student.full_name,
                "PostgreSQL Approved Student",
            )
            self.assertEqual(relational_student.profile["phone"], "555-0124")
            rejection_request = client.post(
                "/student/profile/request-update",
                headers=student_headers,
                json={"updated_fields": {"address": "Integration address"}},
            )
            self.assertEqual(rejection_request.status_code, 201)
            rejected = client.post(
                "/admin/reject-request",
                headers=headers,
                json={
                    "request_id": rejection_request.get_json()["request_id"],
                    "reason": "Additional details required.",
                },
            )
            self.assertEqual(rejected.status_code, 200, rejected.get_json())
            student_requests = client.get(
                "/student/profile/update-requests",
                headers=student_headers,
            )
            self.assertEqual(
                student_requests.status_code,
                200,
                student_requests.get_json(),
            )
            self.assertEqual(
                {item["status"] for item in student_requests.get_json()["requests"]},
                {"Approved", "Rejected"},
            )
            assigned = client.post(
                "/admin/assign-teacher",
                headers=headers,
                json={"teacher_id": teacher_id, "course_id": course_id},
            )
            self.assertEqual(assigned.status_code, 200, assigned.get_json())
            listed = client.get("/admin/assigned-teachers", headers=headers)
            self.assertEqual(listed.status_code, 200, listed.get_json())
            self.assertEqual(listed.get_json()["count"], 1)
            courses = client.get("/admin/courses", headers=headers)
            assigned_course = next(
                item
                for item in courses.get_json()["courses"]
                if item["course_id"] == course_id
            )
            self.assertEqual(assigned_course["teachers_assigned"], 1)
            removed = client.delete(
                "/admin/unassign-teacher",
                headers=headers,
                json={"teacher_id": teacher_id, "course_id": course_id},
            )
            self.assertEqual(removed.status_code, 200, removed.get_json())

            student_id = student.get_json()["student"]["user_id"]
            updated_student = client.put(
                f"/admin/students/{student_id}",
                headers=headers,
                json={
                    "full_name": "PostgreSQL Updated Student",
                    "email": f"updated-student-{marker}@example.invalid",
                },
            )
            self.assertEqual(
                updated_student.status_code,
                200,
                updated_student.get_json(),
            )
            changed_student_password = client.put(
                "/admin/change-student-password",
                headers=headers,
                json={
                    "student_id": student_id,
                    "password": "Postgres-updated-student-password",
                },
            )
            self.assertEqual(
                changed_student_password.status_code,
                200,
                changed_student_password.get_json(),
            )
            updated_student_login = client.post(
                "/auth/login",
                json={
                    "email": f"updated-student-{marker}@example.invalid",
                    "password": "Postgres-updated-student-password",
                },
            )
            self.assertEqual(
                updated_student_login.status_code,
                200,
                updated_student_login.get_json(),
            )
            toggled_student = client.put(
                "/admin/toggle-student",
                headers=headers,
                json={"student_id": student_id},
            )
            self.assertEqual(toggled_student.status_code, 200)
            self.assertFalse(toggled_student.get_json()["is_active"])
            self.assertEqual(
                client.post(
                    "/auth/login",
                    json={
                        "email": f"updated-student-{marker}@example.invalid",
                        "password": "Postgres-updated-student-password",
                    },
                ).status_code,
                403,
            )
            deleted_student = client.delete(
                f"/admin/students/{student_id}",
                headers=headers,
            )
            self.assertEqual(deleted_student.status_code, 200)

            updated_teacher = client.put(
                "/admin/update-teacher",
                headers=headers,
                json={
                    "teacher_id": teacher_id,
                    "full_name": "PostgreSQL Updated Teacher",
                    "email": f"updated-teacher-{marker}@example.invalid",
                    "max_load": 8,
                },
            )
            self.assertEqual(updated_teacher.status_code, 200, updated_teacher.get_json())
            teacher = User.query.filter_by(
                organization_id=organization.id,
                public_id=teacher_id,
                role="Teacher",
            ).one()
            self.assertEqual(teacher.profile["max_load"], 8)
            changed_teacher_password = client.put(
                "/admin/change-teacher-password",
                headers=headers,
                json={
                    "teacher_id": teacher_id,
                    "password": "Postgres-updated-teacher-password",
                },
            )
            self.assertEqual(
                changed_teacher_password.status_code,
                200,
                changed_teacher_password.get_json(),
            )
            updated_teacher_login = client.post(
                "/auth/login",
                json={
                    "email": f"updated-teacher-{marker}@example.invalid",
                    "password": "Postgres-updated-teacher-password",
                },
            )
            self.assertEqual(
                updated_teacher_login.status_code,
                200,
                updated_teacher_login.get_json(),
            )
            toggled_teacher = client.put(
                "/admin/toggle-teacher",
                headers=headers,
                json={"teacher_id": teacher_id},
            )
            self.assertEqual(toggled_teacher.status_code, 200)
            self.assertFalse(toggled_teacher.get_json()["is_active"])
            self.assertEqual(
                client.post(
                    "/auth/login",
                    json={
                        "email": f"updated-teacher-{marker}@example.invalid",
                        "password": "Postgres-updated-teacher-password",
                    },
                ).status_code,
                403,
            )
        finally:
            if headers:
                client.post("/auth/logout", headers=headers)
            if manager_headers:
                client.post("/auth/logout", headers=manager_headers)
            db.session.execute(
                text("DELETE FROM audit_events WHERE organization_id = :org_id"),
                {"org_id": organization.id},
            )
            for table in (
                "profile_update_requests",
                "teacher_assignments",
                "courses",
                "academic_periods",
                "users",
                "organizational_units",
            ):
                db.session.execute(
                    text(f"DELETE FROM {table} WHERE organization_id = :org_id"),
                    {"org_id": organization.id},
                )
            db.session.commit()
            db.session.delete(organization)
            db.session.commit()

    def test_librarian_book_loan_and_fine_workflows(self):
        marker = uuid4().hex
        password = "PostgreSQL-librarian-integration-password"
        password_hash = bcrypt.generate_password_hash(password)
        if isinstance(password_hash, bytes):
            password_hash = password_hash.decode("utf-8")
        organization = Organization(
            name=f"Library Integration Institute {marker[:8]}",
            slug=f"library-integration-{marker}",
            institution_type="college",
            status="active",
        )
        db.session.add(organization)
        db.session.flush()
        librarian = User(
            organization_id=organization.id,
            public_id=f"LIBRARIAN-{marker}",
            email=f"librarian-{marker}@example.invalid",
            password_hash=password_hash,
            full_name="PostgreSQL Integration Librarian",
            role="Librarian",
            is_active=True,
        )
        student = User(
            organization_id=organization.id,
            public_id=f"STUDENT-{marker}",
            email=f"library-student-{marker}@example.invalid",
            password_hash=password_hash,
            full_name="PostgreSQL Library Student",
            role="Student",
            is_active=True,
        )
        db.session.add_all([librarian, student])
        db.session.commit()
        client = self.app.test_client()
        headers = {}
        try:
            login = client.post(
                "/auth/login",
                json={"email": librarian.email, "password": password},
            )
            self.assertEqual(login.status_code, 200, login.get_json())
            headers = {
                "Authorization": f"Bearer {login.get_json()['access_token']}"
            }
            added = client.post(
                "/librarian/books/add",
                headers=headers,
                json={
                    "title": "PostgreSQL Library Systems",
                    "author": "Integration Author",
                    "category": "Technology",
                    "publisher": "Edu Press",
                    "total_copies": 2,
                },
            )
            self.assertEqual(added.status_code, 201, added.get_json())
            book_id = added.get_json()["data"]["book_id"]
            listed = client.get("/librarian/books", headers=headers)
            self.assertEqual(listed.status_code, 200, listed.get_json())
            self.assertEqual(len(listed.get_json()["data"]["items"]), 1)
            updated = client.put(
                f"/librarian/books/update/{book_id}",
                headers=headers,
                json={"description": "PostgreSQL book", "total_copies": 3},
            )
            self.assertEqual(updated.status_code, 200, updated.get_json())
            student_search = client.get(
                "/librarian/students/search?q=PostgreSQL",
                headers=headers,
            )
            self.assertEqual(
                student_search.status_code,
                200,
                student_search.get_json(),
            )
            self.assertEqual(
                student_search.get_json()[0]["student_id"],
                student.public_id,
            )
            today = datetime.utcnow().date()
            issue = client.post(
                "/librarian/books/issue",
                headers=headers,
                json={
                    "book_id": book_id,
                    "student_id": student.public_id,
                    "issue_date": (today - timedelta(days=20)).isoformat(),
                    "due_date": (today - timedelta(days=5)).isoformat(),
                },
            )
            self.assertEqual(issue.status_code, 201, issue.get_json())
            issue_id = issue.get_json()["data"]["issue_id"]
            active = client.get("/librarian/active-issues", headers=headers)
            self.assertEqual(active.status_code, 200, active.get_json())
            details = client.get(
                f"/librarian/issue-details/{issue_id}",
                headers=headers,
            )
            self.assertEqual(details.status_code, 200, details.get_json())
            overdue = client.get("/librarian/books/overdue", headers=headers)
            self.assertEqual(overdue.status_code, 200, overdue.get_json())
            returned = client.post(
                "/librarian/books/return",
                headers=headers,
                json={"issue_id": issue_id, "return_date": today.isoformat()},
            )
            self.assertEqual(returned.status_code, 200, returned.get_json())
            self.assertGreater(returned.get_json()["data"]["fine_amount"], 0)
            fines = client.get("/librarian/fines", headers=headers)
            self.assertEqual(fines.status_code, 200, fines.get_json())
            fine_id = fines.get_json()["data"]["fines"][0]["fine_id"]
            paid = client.post(
                "/librarian/fines/pay",
                headers=headers,
                json={
                    "fine_id": fine_id,
                    "payment_method": "online",
                    "receipt_number": "PG-001",
                },
            )
            self.assertEqual(paid.status_code, 200, paid.get_json())
            for path in (
                "/librarian/dashboard",
                "/librarian/categories",
                "/librarian/books/popular",
                "/librarian/reports/data/issue_return",
                "/librarian/reports/data/popular_books",
                "/librarian/reports/data/overdue",
                "/librarian/reports/data/student_activity",
                "/librarian/reports/data/category_wise",
                "/librarian/reports/library",
            ):
                response = client.get(path, headers=headers)
                self.assertEqual(response.status_code, 200, (path, response.get_json()))
            report = client.get("/librarian/reports/library", headers=headers)
            self.assertEqual(report.mimetype, "application/pdf")
            deleted = client.delete(
                f"/librarian/books/delete/{book_id}",
                headers=headers,
            )
            self.assertEqual(deleted.status_code, 200, deleted.get_json())
        finally:
            if headers:
                client.post("/auth/logout", headers=headers)
            for table in (
                "library_fines",
                "library_loans",
                "library_books",
                "users",
            ):
                db.session.execute(
                    text(f"DELETE FROM {table} WHERE organization_id = :organization_id"),
                    {"organization_id": organization.id},
                )
            db.session.commit()
            db.session.delete(organization)
            db.session.commit()

    @patch("services.account_lifecycle.send_account_action_email")
    def test_manager_student_csv_and_xlsx_import_is_validated_and_atomic(
        self, _send_email
    ):
        marker = uuid4().hex
        password = f"PostgreSQL-Import-Manager-{marker}"
        manager_hash = bcrypt.generate_password_hash(password)
        if isinstance(manager_hash, bytes):
            manager_hash = manager_hash.decode("utf-8")
        organization = Organization(
            name=f"Import Integration Institute {marker[:8]}",
            slug=f"import-integration-{marker}",
            institution_type="college",
            status="active",
        )
        db.session.add(organization)
        db.session.flush()
        department = OrganizationalUnit(
            organization_id=organization.id,
            unit_type="department",
            name="Import Engineering",
            code=f"IMP-{marker[:8]}",
        )
        db.session.add(department)
        db.session.flush()
        period = AcademicPeriod(
            organization_id=organization.id,
            department_id=department.id,
            name=f"Import Year {marker[:8]}",
            period_type="year",
            status="active",
        )
        manager = User(
            organization_id=organization.id,
            public_id=f"IMPORT-MANAGER-{marker}",
            email=f"import-manager-{marker}@example.invalid",
            password_hash=manager_hash,
            full_name="PostgreSQL Import Manager",
            role="Manager",
            is_active=True,
            mfa_enabled=True,
            mfa_secret_encrypted=encrypt_secret("JBSWY3DPEHPK3PXP"),
        )
        db.session.add_all([period, manager])
        db.session.flush()
        admin_hash = bcrypt.generate_password_hash(password)
        if isinstance(admin_hash, bytes):
            admin_hash = admin_hash.decode("utf-8")
        admin = User(
            organization_id=organization.id,
            department_id=department.id,
            public_id=f"IMPORT-ADMIN-{marker}",
            email=f"import-admin-{marker}@example.invalid",
            password_hash=admin_hash,
            full_name="PostgreSQL Import Admin",
            role="Admin",
            is_active=True,
        )
        db.session.add(admin)
        db.session.commit()

        def cleanup_import_fixture():
            db.session.rollback()
            db.session.execute(
                text("DELETE FROM audit_events WHERE organization_id = :org_id"),
                {"org_id": organization.id},
            )
            db.session.execute(
                text(
                    "DELETE FROM password_reset_tokens WHERE user_id IN "
                    "(SELECT id FROM users WHERE organization_id = :org_id)"
                ),
                {"org_id": organization.id},
            )
            db.session.execute(
                text(
                    "DELETE FROM sessions WHERE user_id IN "
                    "(SELECT id FROM users WHERE organization_id = :org_id)"
                ),
                {"org_id": organization.id},
            )
            db.session.execute(
                text("DELETE FROM users WHERE organization_id = :org_id"),
                {"org_id": organization.id},
            )
            db.session.execute(
                text("DELETE FROM academic_periods WHERE organization_id = :org_id"),
                {"org_id": organization.id},
            )
            db.session.execute(
                text("DELETE FROM organizational_units WHERE organization_id = :org_id"),
                {"org_id": organization.id},
            )
            db.session.commit()
            db.session.delete(organization)
            db.session.commit()

        self.addCleanup(cleanup_import_fixture)
        client = self.app.test_client()
        manager_login = client.post(
            "/auth/login",
            json={
                "email": manager.email,
                "password": password,
                "totp_code": totp("JBSWY3DPEHPK3PXP"),
            },
        )
        self.assertEqual(manager_login.status_code, 200, manager_login.get_json())
        manager_headers = {
            "Authorization": f"Bearer {manager_login.get_json()['access_token']}"
        }
        admin_login = client.post(
            "/auth/login",
            json={"email": admin.email, "password": password},
        )
        self.assertEqual(admin_login.status_code, 200, admin_login.get_json())
        admin_headers = {
            "Authorization": f"Bearer {admin_login.get_json()['access_token']}"
        }
        csv_payload = (
            "full_name,email,department_key,year_sem_id\n"
            f"CSV Student,csv-{marker}@example.invalid,{department.code},{period.id}\n"
            f"Broken Student,broken-{marker}@example.invalid,UNKNOWN,{period.id}\n"
        ).encode("utf-8")
        preview = client.post(
            "/admin/students/import",
            headers=manager_headers,
            data={
                "mode": "preview",
                "file": (BytesIO(csv_payload), "students.csv"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(preview.status_code, 200, preview.get_json())
        self.assertEqual(preview.get_json()["valid_rows"], 1)
        self.assertEqual(preview.get_json()["invalid_rows"], 1)
        self.assertEqual(
            User.query.filter_by(
                organization_id=organization.id,
                role="Student",
            ).count(),
            0,
        )

        denied = client.post(
            "/admin/students/import",
            headers=admin_headers,
            data={
                "mode": "preview",
                "file": (BytesIO(csv_payload), "students.csv"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(denied.status_code, 403)

        invalid_import = client.post(
            "/admin/students/import",
            headers=manager_headers,
            data={
                "mode": "import",
                "file": (BytesIO(csv_payload), "students.csv"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(invalid_import.status_code, 422)
        self.assertEqual(invalid_import.get_json()["imported"], 0)
        self.assertEqual(
            User.query.filter_by(
                organization_id=organization.id,
                role="Student",
            ).count(),
            0,
        )

        valid_csv = (
            "full_name,email,department_key,year_sem_id\n"
            f"CSV Student,csv-{marker}@example.invalid,{department.code},{period.id}\n"
        ).encode("utf-8")
        imported = client.post(
            "/admin/students/import",
            headers=manager_headers,
            data={
                "mode": "import",
                "file": (BytesIO(valid_csv), "students.csv"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(imported.status_code, 201, imported.get_json())
        self.assertEqual(imported.get_json()["imported"], 1)
        csv_student = User.query.filter_by(
            organization_id=organization.id,
            email=f"csv-{marker}@example.invalid",
        ).one()
        self.assertFalse(csv_student.is_active)
        self.assertFalse(bcrypt.check_password_hash(csv_student.password_hash, "changeme123"))
        self.assertEqual(
            client.post(
                "/auth/login",
                json={
                    "email": csv_student.email,
                    "password": "PostgreSQL-Activated-Account-Password",
                },
            ).status_code,
            403,
        )
        self.assertEqual(
            PasswordResetToken.query.filter_by(
                user_id=csv_student.id,
                purpose="activation",
            ).count(),
            1,
        )

        from openpyxl import Workbook

        workbook = Workbook()
        worksheet = workbook.active
        worksheet.append(["full_name", "email", "department_key", "year_sem_id"])
        worksheet.append(
            [
                "XLSX Student",
                f"xlsx-{marker}@example.invalid",
                department.code,
                str(period.id),
            ]
        )
        xlsx_payload = BytesIO()
        workbook.save(xlsx_payload)
        workbook.close()
        xlsx_import = client.post(
            "/admin/students/import",
            headers=manager_headers,
            data={
                "mode": "import",
                "file": (BytesIO(xlsx_payload.getvalue()), "students.xlsx"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(xlsx_import.status_code, 201, xlsx_import.get_json())
        self.assertEqual(xlsx_import.get_json()["imported"], 1)

        client.post("/auth/logout", headers=manager_headers)
        client.post("/auth/logout", headers=admin_headers)

    def test_finance_postgres_workflows_idempotency_and_concurrency(self):
        marker = uuid4().hex
        organization = Organization(
            name=f"Finance PostgreSQL Institute {marker[:8]}",
            slug=f"finance-pg-{marker}",
            institution_type="college",
            status="active",
        )
        db.session.add(organization)
        db.session.flush()
        password_hash = bcrypt.generate_password_hash("Finance-PostgreSQL-Password")
        if isinstance(password_hash, bytes):
            password_hash = password_hash.decode("utf-8")
        manager = User(
            organization_id=organization.id,
            public_id=f"MGR-FIN-{marker}",
            email=f"manager-fin-{marker}@example.invalid",
            password_hash=password_hash,
            full_name="PostgreSQL Finance Manager",
            role="Manager",
            is_active=True,
        )
        student = User(
            organization_id=organization.id,
            public_id=f"STU-FIN-{marker}",
            email=f"student-fin-{marker}@example.invalid",
            password_hash=password_hash,
            full_name="PostgreSQL Finance Student",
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
        client = self.app.test_client()

        denied = client.get(
            "/manager/finance/overview",
            headers=student_headers,
        )
        self.assertEqual(denied.status_code, 403)

        structure = client.post(
            "/manager/finance/fee-structures",
            headers=manager_headers,
            json={"name": "Tuition", "amount": "1000.00", "due_on": "2026-12-31"},
        )
        self.assertEqual(structure.status_code, 201, structure.get_json())
        fee_id = structure.get_json()["fee_structure"]["id"]

        assignment = client.post(
            "/manager/finance/assignments",
            headers=manager_headers,
            json={
                "student_id": student.public_id,
                "fee_structure_id": fee_id,
                "concession_amount": "0",
            },
        )
        self.assertEqual(assignment.status_code, 201, assignment.get_json())
        assignment_id = assignment.get_json()["assignment_id"]

        concession = client.post(
            "/manager/finance/concessions",
            headers=manager_headers,
            json={
                "assignment_id": assignment_id,
                "amount": "100.00",
                "reason": "PostgreSQL scholarship test",
            },
        )
        self.assertEqual(concession.status_code, 201, concession.get_json())

        installment = client.post(
            "/manager/finance/installments",
            headers=manager_headers,
            json={
                "assignment_id": assignment_id,
                "name": "First installment",
                "amount": "300.00",
                "due_on": "2026-12-31",
            },
        )
        self.assertEqual(installment.status_code, 201, installment.get_json())

        def concurrent_payment(amount, reference, idempotency_key):
            request_client = self.app.test_client()
            return request_client.post(
                "/manager/finance/payments",
                headers=manager_headers,
                json={
                    "assignment_id": assignment_id,
                    "amount": amount,
                    "method": "cash",
                    "reference": reference,
                    "idempotency_key": idempotency_key,
                },
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(
                    concurrent_payment,
                    "500.00",
                    f"CONC-{marker}-A",
                    f"IDEM-CONCURRENT-{marker}",
                ),
                executor.submit(
                    concurrent_payment,
                    "500.00",
                    f"CONC-{marker}-B",
                    f"IDEM-CONCURRENT-{marker}",
                ),
            ]
            responses = [future.result() for future in futures]
        statuses = sorted(response.status_code for response in responses)
        self.assertIn(201, statuses)
        self.assertIn(200, statuses)
        duplicate_responses = [
            response for response in responses
            if response.status_code == 200
        ]
        self.assertTrue(duplicate_responses[0].get_json()["duplicate"])

        overpayment = client.post(
            "/manager/finance/payments",
            headers=manager_headers,
            json={
                "assignment_id": assignment_id,
                "amount": "999999.00",
                "method": "cash",
                "reference": f"CONC-{marker}-OVER",
            },
        )
        self.assertEqual(overpayment.status_code, 422)

        invalid_values = ("NaN", "Infinity", "-1.00", "1.001")
        for invalid in invalid_values:
            invalid_payment = client.post(
                "/manager/finance/payments",
                headers=manager_headers,
                json={
                    "assignment_id": assignment_id,
                    "amount": invalid,
                    "method": "cash",
                    "reference": f"CONC-{marker}-{invalid}",
                },
            )
            self.assertEqual(invalid_payment.status_code, 422)

        history = client.get(
            "/manager/finance/payments/history",
            headers=manager_headers,
        )
        self.assertEqual(history.status_code, 200)
        self.assertGreaterEqual(len(history.get_json()["payments"]), 1)

        manager_receipt = client.get(
            f"/manager/finance/payments/{FeePayment.query.filter_by(organization_id=organization.id).first().id}/receipt",
            headers=manager_headers,
        )
        self.assertEqual(manager_receipt.status_code, 200)
        self.assertFalse(manager_receipt.get_json()["receipt"]["gateway_confirmed"])

        student_history = client.get(
            "/student/finance/payments",
            headers=student_headers,
        )
        self.assertEqual(student_history.status_code, 200)
        payment_id = student_history.get_json()["payments"][0]["payment_id"]
        student_receipt = client.get(
            f"/student/finance/payments/{payment_id}/receipt",
            headers=student_headers,
        )
        self.assertEqual(student_receipt.status_code, 200)
        self.assertFalse(student_receipt.get_json()["receipt"]["gateway_confirmed"])

        installments = client.get(
            "/student/finance/installments",
            headers=student_headers,
        )
        self.assertEqual(installments.status_code, 200)
        self.assertEqual(len(installments.get_json()["installments"]), 1)

        waived = client.post(
            f"/manager/finance/assignments/{assignment_id}/waive",
            headers=manager_headers,
            json={"reason": "PostgreSQL waiver test"},
        )
        self.assertEqual(waived.status_code, 200)

        account = client.get(
            "/student/finance/account",
            headers=student_headers,
        )
        self.assertEqual(account.status_code, 200)
        row = account.get_json()["accounts"][0]
        self.assertLessEqual(
            Decimal(row["paid_amount"]),
            Decimal(row["payable_amount"]),
        )

        organization_id = organization.id
        db.session.remove()
        restarted = create_app(
            {
                "TESTING": True,
                "DATABASE_BACKEND": "postgres",
                "SQLALCHEMY_DATABASE_URI": POSTGRES_TEST_URL,
                "INSTITUTION_MFA_ENCRYPTION_KEY": Fernet.generate_key().decode("ascii"),
            }
        )
        restarted_context = restarted.app_context()
        restarted_context.push()
        persisted = FeePayment.query.filter_by(organization_id=organization_id).count()
        persisted_assignment = StudentFeeAssignment.query.filter_by(
            organization_id=organization_id,
            id=UUID(str(assignment_id)),
        ).first()
        self.assertGreaterEqual(persisted, 1)
        self.assertIsNotNone(persisted_assignment)
        restarted_context.pop()

        db.session.execute(
            text("DELETE FROM fee_payments WHERE organization_id = :organization_id"),
            {"organization_id": organization_id},
        )
        db.session.execute(
            text("DELETE FROM scholarship_concessions WHERE organization_id = :organization_id"),
            {"organization_id": organization_id},
        )
        db.session.execute(
            text("DELETE FROM fee_installments WHERE organization_id = :organization_id"),
            {"organization_id": organization_id},
        )
        db.session.execute(
            text("DELETE FROM student_fee_assignments WHERE organization_id = :organization_id"),
            {"organization_id": organization_id},
        )
        db.session.execute(
            text("DELETE FROM fee_structures WHERE organization_id = :organization_id"),
            {"organization_id": organization_id},
        )
        db.session.execute(
            text("DELETE FROM audit_events WHERE organization_id = :organization_id"),
            {"organization_id": organization_id},
        )
        db.session.execute(
            text(
                "DELETE FROM refresh_tokens WHERE user_id IN "
                "(SELECT id FROM users WHERE organization_id = :organization_id)"
            ),
            {"organization_id": organization_id},
        )
        db.session.execute(
            text(
                "DELETE FROM sessions WHERE user_id IN "
                "(SELECT id FROM users WHERE organization_id = :organization_id)"
            ),
            {"organization_id": organization_id},
        )
        db.session.execute(
            text("DELETE FROM users WHERE organization_id = :organization_id"),
            {"organization_id": organization_id},
        )
        db.session.execute(
            text("DELETE FROM organizations WHERE id = :organization_id"),
            {"organization_id": organization_id},
        )
        db.session.commit()

    def test_postgres_backup_is_created_and_validated(self):
        with tempfile.TemporaryDirectory(prefix="edunexus-pg-backup-") as directory:
            self.app.config["POSTGRES_BACKUP_DIRECTORY"] = directory
            self.app.config["BACKUP_ENCRYPTION_KEY"] = Fernet.generate_key().decode("ascii")
            backup = create_postgres_backup()
            try:
                self.assertEqual(backup.status, "completed")
                self.assertTrue(Path(backup.file_path).is_file())
                self.assertGreater(Path(backup.file_path).stat().st_size, 0)
                self.assertTrue(backup.file_path.endswith(".dump.enc"))
            finally:
                backup_path = Path(backup.file_path)
                db.session.delete(backup)
                db.session.commit()
                if backup_path.exists():
                    backup_path.unlink()

    def test_uploaded_file_backup_is_encrypted_restorable_and_retained(self):
        with tempfile.TemporaryDirectory(prefix="edunexus-file-backup-") as directory:
            root = Path(directory)
            uploads = root / "uploads-active"
            backups = root / "backups"
            restore_target = root / "staging-restore"
            uploads.mkdir()
            backups.mkdir()
            source_file = uploads / "course-handout.txt"
            source_file.write_bytes(b"PostgreSQL-backed resource file")
            self.app.config.update(
                {
                    "UPLOAD_FOLDER": str(uploads),
                    "POSTGRES_BACKUP_DIRECTORY": str(backups),
                    "STORAGE_PROVIDER": "local",
                    "BACKUP_ENCRYPTION_KEY": Fernet.generate_key().decode("ascii"),
                    "BACKUP_RETENTION_DAYS": 1,
                }
            )
            backup = create_file_backup()
            backup_path = Path(backup.file_path)
            try:
                self.assertEqual(backup.status, "completed")
                self.assertTrue(str(backup_path).endswith(".tar.enc"))
                decrypted = Fernet(
                    self.app.config["BACKUP_ENCRYPTION_KEY"].encode("ascii")
                ).decrypt(backup_path.read_bytes())
                with tarfile.open(fileobj=BytesIO(decrypted), mode="r:") as archive:
                    member = archive.extractfile("uploads/course-handout.txt")
                    self.assertIsNotNone(member)
                    self.assertEqual(
                        member.read(),
                        b"PostgreSQL-backed resource file",
                    )

                restored = restore_file_backup(backup_path, restore_target)
                self.assertEqual(
                    (restored / "course-handout.txt").read_bytes(),
                    b"PostgreSQL-backed resource file",
                )
                with self.assertRaisesRegex(ValueError, "must not already exist"):
                    restore_file_backup(backup_path, restore_target)
                with self.assertRaisesRegex(ValueError, "separate from active uploads"):
                    restore_file_backup(backup_path, uploads)

                stale_file = backups / "stale-backup.tar"
                stale_file.write_bytes(b"expired")
                old_timestamp = datetime.utcnow().timestamp() - 3 * 86400
                os.utime(stale_file, (old_timestamp, old_timestamp))
                removed = apply_backup_retention()
                self.assertIn(str(stale_file), removed)
                self.assertFalse(stale_file.exists())
            finally:
                db.session.delete(backup)
                db.session.commit()
                if backup_path.exists():
                    backup_path.unlink()

    def test_postgres_restore_targets_a_separate_staging_database(self):
        source_url = make_url(POSTGRES_TEST_URL)
        maintenance_url = source_url.set(database="postgres")
        stage_name = f"edunexus_restore_test_{uuid4().hex[:12]}"
        quoted_database = db.engine.dialect.identifier_preparer.quote(stage_name)
        maintenance_engine = create_engine(
            maintenance_url,
            isolation_level="AUTOCOMMIT",
            connect_args={"connect_timeout": 5},
        )
        with maintenance_engine.connect() as connection:
            can_create_database = connection.execute(
                text(
                    "SELECT rolcreatedb FROM pg_roles "
                    "WHERE rolname = current_user"
                )
            ).scalar_one()
        if not can_create_database:
            maintenance_engine.dispose()
            self.skipTest(
                "The PostgreSQL test role needs CREATEDB to create an isolated restore target."
            )

        with tempfile.TemporaryDirectory(prefix="edunexus-pg-backup-") as directory:
            self.app.config["POSTGRES_BACKUP_DIRECTORY"] = directory
            self.app.config["BACKUP_ENCRYPTION_KEY"] = Fernet.generate_key().decode("ascii")
            backup = None
            stage_created = False
            try:
                source_role_count = db.session.execute(
                    text("SELECT count(*) FROM roles")
                ).scalar_one()
                backup = create_postgres_backup()
                self.assertEqual(backup.status, "completed")
                self.assertTrue(Path(backup.file_path).is_file())
                self.assertGreater(Path(backup.file_path).stat().st_size, 0)

                with maintenance_engine.connect() as connection:
                    connection.exec_driver_sql(
                        f"CREATE DATABASE {quoted_database}"
                    )
                stage_created = True
                target_url = source_url.set(database=stage_name)
                restore_postgres_backup(backup.file_path, target_url)

                stage_engine = create_engine(target_url, connect_args={"connect_timeout": 5})
                try:
                    with stage_engine.connect() as connection:
                        revision = connection.execute(
                            text("SELECT version_num FROM alembic_version")
                        ).scalar_one()
                        self.assertEqual(revision, "b6e4f1a9c203")
                        role_count = connection.execute(
                            text("SELECT count(*) FROM roles")
                        ).scalar_one()
                        self.assertEqual(role_count, source_role_count)
                finally:
                    stage_engine.dispose()
            finally:
                if backup is not None:
                    db.session.delete(backup)
                    db.session.commit()
                if stage_created:
                    with maintenance_engine.connect() as connection:
                        connection.exec_driver_sql(
                            f"DROP DATABASE {quoted_database}"
                        )
                maintenance_engine.dispose()


if __name__ == "__main__":
    unittest.main()
