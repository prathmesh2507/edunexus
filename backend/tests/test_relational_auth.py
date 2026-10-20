import os
import tempfile
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from flask import jsonify

with patch.dict(os.environ, {"FLASK_ENV": "testing"}):
    from app import create_app

from extensions import bcrypt, db
from database.initialization import initialize_postgres, seed_platform_records
from middleware.auth_middleware import role_required
from models.relational import (
    AcademicPeriod,
    BackupRecord,
    Course,
    DirectMessage,
    Enrollment,
    Mark,
    OrganizationalUnit,
    Permission,
    Role,
    SubscriptionPlan,
    TeacherAssignment,
    User,
    Organization,
)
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

    def test_platform_owner_requires_mfa_and_cannot_expose_academic_data(self):
        password_hash = bcrypt.generate_password_hash("platform-owner-test-password")
        if isinstance(password_hash, bytes):
            password_hash = password_hash.decode("utf-8")
        self.app.config.update(
            PLATFORM_OWNER_USERNAME="platform-owner",
            PLATFORM_OWNER_PASSWORD_HASH=password_hash,
            PLATFORM_OWNER_TOTP_SECRET="JBSWY3DPEHPK3PXP",
        )
        from routes.platform_routes import _totp

        denied = self.client.post(
            "/platform/login",
            json={
                "username": "platform-owner",
                "password": "platform-owner-test-password",
                "totp_code": "000000",
            },
        )
        self.assertEqual(denied.status_code, 401)

        accepted = self.client.post(
            "/platform/login",
            json={
                "username": "platform-owner",
                "password": "platform-owner-test-password",
                "totp_code": _totp("JBSWY3DPEHPK3PXP"),
            },
        )
        self.assertEqual(accepted.status_code, 200, accepted.get_json())
        headers = {"Authorization": f"Bearer {accepted.get_json()['access_token']}"}
        health = self.client.get("/platform/health", headers=headers)
        self.assertEqual(health.status_code, 200, health.get_json())
        self.assertFalse(health.get_json()["academic_data_exposure"])
        self.assertEqual(
            self.client.get("/platform/academic/anything").status_code,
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
        db.session.commit()

        login = self._login()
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
                "password": "secure-admin-password",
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
                downloaded.close()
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
        db.session.add(admin)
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
        dashboard = self.client.get("/admin/dashboard", headers=headers)
        self.assertEqual(dashboard.status_code, 200, dashboard.get_json())
        created_teacher = self.client.post(
            "/admin/create-teacher",
            headers=headers,
            json={
                "full_name": "Created Teacher",
                "email": "created-teacher@example.test",
                "password": "created-teacher-password",
            },
        )
        self.assertEqual(
            created_teacher.status_code,
            201,
            created_teacher.get_json(),
        )
        teacher_id = created_teacher.get_json()["teacher"]["teacher_id"]
        teachers = self.client.get("/admin/teachers", headers=headers)
        self.assertEqual(teachers.status_code, 200, teachers.get_json())
        self.assertEqual(teachers.get_json()[0]["user_id"], teacher_id)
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
        student = self.client.post(
            "/admin/create-student",
            headers=headers,
            json={
                "full_name": "Created Student",
                "email": "created-student@example.test",
                "password": "created-student-password",
                "year_sem_id": str(AcademicPeriod.query.one().id),
            },
        )
        self.assertEqual(student.status_code, 201, student.get_json())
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


if __name__ == "__main__":
    unittest.main()
