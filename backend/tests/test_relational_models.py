import unittest
import os
from unittest.mock import patch

from sqlalchemy import event
from sqlalchemy.exc import IntegrityError

with patch.dict(os.environ, {"FLASK_ENV": "testing"}):
    from app import create_app

from extensions import db
from models.relational import (
    AcademicPeriod,
    Course,
    Enrollment,
    OrganizationalUnit,
    Organization,
    User,
)


class RelationalModelTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, {"FLASK_ENV": "testing"}):
            self.app = create_app(
                {
                    "TESTING": True,
                    "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                }
            )
        self.app_context = self.app.app_context()
        self.app_context.push()

        def enable_foreign_keys(connection, _record):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        event.listen(db.engine, "connect", enable_foreign_keys)
        db.create_all()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_user_emails_are_unique_within_an_organization(self):
        first_org = Organization(
            name="North College",
            slug="north-college",
            institution_type="college",
        )
        second_org = Organization(
            name="South College",
            slug="south-college",
            institution_type="college",
        )
        db.session.add_all([first_org, second_org])
        db.session.flush()
        db.session.add_all(
            [
                User(
                    organization_id=first_org.id,
                    public_id="STU-1",
                    full_name="Alex North",
                    email="alex@example.edu",
                    password_hash="hashed",
                    role="Student",
                ),
                User(
                    organization_id=second_org.id,
                    public_id="STU-1",
                    full_name="Alex South",
                    email="alex@example.edu",
                    password_hash="hashed",
                    role="Student",
                ),
            ]
        )
        db.session.commit()

        duplicate = User(
            organization_id=first_org.id,
            public_id="STU-2",
            full_name="Duplicate Email",
            email="alex@example.edu",
            password_hash="hashed",
            role="Student",
        )
        db.session.add(duplicate)
        with self.assertRaises(IntegrityError):
            db.session.commit()
        db.session.rollback()

    def test_enrollment_cannot_link_a_student_to_another_tenant_course(self):
        first_org = Organization(
            name="North College",
            slug="north-college",
            institution_type="college",
        )
        second_org = Organization(
            name="South College",
            slug="south-college",
            institution_type="college",
        )
        db.session.add_all([first_org, second_org])
        db.session.flush()

        student = User(
            organization_id=second_org.id,
            public_id="STU-1",
            full_name="Alex South",
            email="alex@example.edu",
            password_hash="hashed",
            role="Student",
        )
        department = OrganizationalUnit(
            organization_id=first_org.id,
            unit_type="department",
            name="Science",
            code="SCI",
        )
        period = AcademicPeriod(
            organization_id=first_org.id,
            name="2026-27",
            period_type="academic_year",
        )
        db.session.add_all([student, department, period])
        db.session.flush()
        course = Course(
            organization_id=first_org.id,
            department_id=department.id,
            academic_period_id=period.id,
            code="SCI-101",
            name="Foundations of Science",
        )
        db.session.add(course)
        db.session.flush()

        db.session.add(
            Enrollment(
                organization_id=first_org.id,
                student_id=student.id,
                course_id=course.id,
            )
        )
        with self.assertRaises(IntegrityError):
            db.session.commit()
        db.session.rollback()


if __name__ == "__main__":
    unittest.main()
