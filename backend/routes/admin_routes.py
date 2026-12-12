# backend/routes/admin_routes.py
from flask import Blueprint, current_app, g, request, jsonify, send_file
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from middleware.auth_middleware import role_required
from datetime import datetime, timezone
import csv
import io
import itertools
import json
import random
import re
import string
import secrets
from sqlalchemy import func, select

# utilities from your project
from utils.id_generator import generate_unique_id
from utils.security import hash_password
from services.auth_service import revoke_user_sessions
from services.account_lifecycle import (
    deliver_account_activation,
    issue_activation_token,
)

# try to import reportlab for PDF export, optional
try:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    REPORTLAB_AVAILABLE = True
except Exception:
    REPORTLAB_AVAILABLE = False

admin_bp = Blueprint("admin_bp", __name__)
_IMPORT_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# -------------------------
# Helpers
# -------------------------
def get_admin_department_key(user_id):
    """
    Find the department_key where this admin is assigned.
    Assumes manager assigned admin by setting departments.assigned_admin = user_id
    Returns department_key (str) or None.
    """
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import OrganizationalUnit, User

        admin = db.session.get(User, getattr(g, "user_id", None))
        if not admin or not admin.department_id:
            return None
        department = OrganizationalUnit.query.filter_by(
            id=admin.department_id,
            organization_id=admin.organization_id,
            unit_type="department",
            is_active=True,
        ).first()
        return department.code if department else None
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


def _relational_admin_context(department_key=None):
    from extensions import db
    from models.relational import OrganizationalUnit, User

    admin = db.session.get(User, getattr(g, "user_id", None))
    if not admin or not admin.organization_id:
        return None, None
    department = None
    if admin.role == "Manager" and department_key:
        department = OrganizationalUnit.query.filter_by(
            organization_id=admin.organization_id,
            unit_type="department",
            code=department_key,
            is_active=True,
        ).first()
    elif admin.department_id:
        department = OrganizationalUnit.query.filter_by(
            id=admin.department_id,
            organization_id=admin.organization_id,
            unit_type="department",
            is_active=True,
        ).first()
    return admin, department


def resolve_department_key_from_request(data, admin_user_id):
    """
    Accept department_key in data; if missing, try to get admin's assigned department_key.
    """
    department_key = data.get("department_key")
    if department_key:
        return department_key
    return get_admin_department_key(admin_user_id)


# -------------------------
# Admin Dashboard (scoped)
# -------------------------
@admin_bp.route("/dashboard", methods=["GET"])
@jwt_required()
@role_required("Admin")
def admin_dashboard():
    jwt_sub = get_jwt_identity()  # this is the user_id string
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")

    dept_key = get_admin_department_key(admin_user_id)
    if not dept_key:
        return jsonify({"msg": "No department assigned to this admin"}), 403
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from models.relational import (
            AcademicPeriod,
            AttendanceRecord,
            Course,
            ProfileUpdateRequest,
            User,
        )

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        organization_id = admin.organization_id
        total_students = User.query.filter_by(
            organization_id=organization_id,
            department_id=department.id,
            role="Student",
        ).count()
        total_teachers = User.query.filter_by(
            organization_id=organization_id,
            department_id=department.id,
            role="Teacher",
        ).count()
        department_courses = Course.query.filter_by(
            organization_id=organization_id,
            department_id=department.id,
        ).all()
        student_ids = [
            user.id
            for user in User.query.filter_by(
                organization_id=organization_id,
                department_id=department.id,
                role="Student",
            ).all()
        ]
        pending_requests = (
            ProfileUpdateRequest.query.filter(
                ProfileUpdateRequest.organization_id == organization_id,
                ProfileUpdateRequest.student_id.in_(student_ids),
                ProfileUpdateRequest.status == "pending",
            ).count()
            if student_ids
            else 0
        )
        periods = AcademicPeriod.query.filter_by(
            organization_id=organization_id,
            department_id=department.id,
        ).order_by(AcademicPeriod.name).all()
        course_ids = [course.id for course in department_courses]
        attendance_records = (
            AttendanceRecord.query.filter(
                AttendanceRecord.organization_id == organization_id,
                AttendanceRecord.course_id.in_(course_ids),
            ).all()
            if course_ids
            else []
        )
        attendance_avg = (
            round(
                sum(record.status == "present" for record in attendance_records)
                / len(attendance_records)
                * 100,
                2,
            )
            if attendance_records
            else None
        )
        return jsonify(
            {
                "status": "ok",
                "stats": {
                    "department_key": department.code,
                    "department_name": department.name,
                    "total_students": total_students,
                    "total_teachers": total_teachers,
                    "total_courses": len(department_courses),
                    "pending_requests": pending_requests,
                    "attendance_avg": attendance_avg,
                    "years_sems": [
                        {
                            "_id": str(period.id),
                            "department_key": department.code,
                            "name": period.name,
                            "type": period.period_type,
                            **(period.configuration or {}),
                            "created_at": period.created_at,
                        }
                        for period in periods
                    ],
                },
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# -------------------------
# Create Year/Sem (Admin-scoped)
# -------------------------
@admin_bp.route("/create-year-sem", methods=["POST"])
@jwt_required()
@role_required("Admin")
def admin_create_year_sem():
    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")

    data = request.get_json() or {}
    name = data.get("name")
    type_ = data.get("type", "year")  # 'year' or 'sem'
    start_month = data.get("start_month")  # e.g., "July 2025"
    end_month = data.get("end_month")
    department_key = get_admin_department_key(admin_user_id)

    if not department_key:
        return (
            jsonify(
                {"msg": "department_key missing and admin has no assigned department"}
            ),
            400,
        )
    if not name or type_ not in ("year", "sem"):
        return jsonify({"msg": "Invalid name or type"}), 422
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from sqlalchemy.exc import IntegrityError
        from extensions import db
        from models.relational import AcademicPeriod, AuditEvent

        admin, department = _relational_admin_context()
        if not admin or not department or department.code != department_key:
            return jsonify({"msg": "Invalid department_key"}), 404
        period_name = name.strip() if isinstance(name, str) else ""
        if not period_name:
            return jsonify({"msg": "Invalid name or type"}), 422
        period = AcademicPeriod(
            organization_id=admin.organization_id,
            department_id=department.id,
            name=period_name,
            period_type=type_,
            configuration={
                key: value
                for key, value in {
                    "start_month": start_month,
                    "end_month": end_month,
                }.items()
                if value is not None
            },
        )
        try:
            db.session.add(period)
            db.session.flush()
            db.session.add(
                AuditEvent(
                    organization_id=admin.organization_id,
                    actor_id=admin.id,
                    action=f"academic_period.{type_}_created",
                    outcome="success",
                    resource_type="academic_period",
                    resource_id=str(period.id),
                )
            )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"msg": "Academic period already exists"}), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL academic period creation failed")
            return jsonify({"msg": "Academic period could not be created"}), 500
        return jsonify(
            {
                "status": "ok",
                "msg": f'{type_.capitalize()} "{period_name}" created',
                "data": {
                    "department_key": department.code,
                    "name": period.name,
                    "type": period.period_type,
                    **(period.configuration or {}),
                    "created_at": period.created_at,
                },
            }
        ), 201
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# -------------------------
# Create Course / Subject
# -------------------------
def generate_course_code(name):
    words = name.strip().split()

    # Take first 2 meaningful words
    prefix = "".join(word[0].upper() for word in words[:2])

    # Fallback if only one word
    if len(prefix) < 2:
        prefix = (prefix + "X")[:2]

    number = random.randint(100, 499)

    return f"{prefix}{number}"



@admin_bp.route("/create-course", methods=["POST"])
@jwt_required()
@role_required("Admin")
def create_course():
    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")

    data = request.get_json() or {}
    name = (data.get("course_name") or "").strip()
    department_key = get_admin_department_key(admin_user_id)
    if not department_key or not name:
        return jsonify({"msg": "department_key and course_name required"}), 422

    year_sem_name = (data.get("year_sem_name") or "").strip()
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from sqlalchemy.exc import IntegrityError
        from extensions import db
        from models.relational import AcademicPeriod, AuditEvent, Course

        admin, department = _relational_admin_context()
        if not admin or not department or department.code != department_key:
            return jsonify({"msg": "Invalid department_key"}), 403
        if not year_sem_name:
            return jsonify({"msg": "year_sem_name is required"}), 422
        period = AcademicPeriod.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
            name=year_sem_name,
        ).first()
        if not period:
            return jsonify(
                {"msg": "Academic period does not exist in your department"}
            ), 422
        code = generate_course_code(name)
        while Course.query.filter_by(
            organization_id=admin.organization_id,
            code=code,
            academic_period_id=period.id,
        ).first():
            code = generate_course_code(name)
        course = Course(
            organization_id=admin.organization_id,
            department_id=department.id,
            academic_period_id=period.id,
            code=code,
            name=name,
        )
        try:
            db.session.add(course)
            db.session.flush()
            db.session.add(
                AuditEvent(
                    organization_id=admin.organization_id,
                    actor_id=admin.id,
                    action="course.created",
                    outcome="success",
                    resource_type="course",
                    resource_id=str(course.id),
                )
            )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"msg": "Course code already exists"}), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL course creation failed")
            return jsonify({"msg": "Course could not be created"}), 500
        return jsonify(
            {
                "status": "ok",
                "msg": "Course created",
                "course": {
                    "course_id": course.code,
                    "name": course.name,
                    "code": course.code,
                    "department_key": department.code,
                    "year_sem_name": period.name,
                    "created_at": course.created_at,
                },
            }
        ), 201
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# -------------------------#
# Assign Teacher to Course
# -------------------------#
@admin_bp.route("/assign-teacher", methods=["POST"])
@jwt_required()
@role_required("Admin")
def assign_teacher():

    admin_user_id = get_jwt_identity()
    if isinstance(admin_user_id, dict):
        admin_user_id = admin_user_id.get("user_id")

    data = request.get_json() or {}
    teacher_id = data.get("teacher_id")
    course_id = data.get("course_id")

    department_key = get_admin_department_key(admin_user_id)

    if not (teacher_id and course_id and department_key):
        return jsonify({"msg": "Missing fields"}), 422
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from sqlalchemy.exc import IntegrityError
        from extensions import db
        from models.relational import AuditEvent, Course, TeacherAssignment, User

        admin, department = _relational_admin_context()
        course = Course.query.filter_by(
            organization_id=getattr(g, "organization_id", None),
            code=str(course_id),
            department_id=department.id if department else None,
        ).first()
        teacher = User.query.filter_by(
            organization_id=getattr(g, "organization_id", None),
            public_id=str(teacher_id),
            role="Teacher",
            department_id=department.id if department else None,
            is_active=True,
        ).first()
        if not admin or not department or not course:
            return jsonify({"msg": "Invalid course for your department"}), 400
        if not teacher:
            return jsonify({"msg": "Invalid or inactive teacher for your department"}), 400
        existing_assignment = TeacherAssignment.query.filter_by(
            organization_id=admin.organization_id,
            teacher_id=teacher.id,
            course_id=course.id,
        ).first()
        if existing_assignment:
            return jsonify({"msg": "Teacher already assigned to this course"}), 400
        workload = TeacherAssignment.query.filter_by(
            organization_id=admin.organization_id,
            teacher_id=teacher.id,
        ).count()
        try:
            max_load = int((teacher.profile or {}).get("max_load", 6))
        except (TypeError, ValueError):
            current_app.logger.error(
                "Invalid max_load configured for teacher %s", teacher.public_id
            )
            return jsonify({"msg": "Teacher workload configuration is invalid"}), 500
        if workload >= max_load:
            return jsonify(
                {"msg": f"Teacher workload exceeded (max {max_load} courses)"}
            ), 400
        assignment = TeacherAssignment(
            organization_id=admin.organization_id,
            teacher_id=teacher.id,
            course_id=course.id,
            assigned_by_id=admin.id,
        )
        try:
            db.session.add(assignment)
            db.session.flush()
            db.session.add(
                AuditEvent(
                    organization_id=admin.organization_id,
                    actor_id=admin.id,
                    action="teacher.assigned",
                    outcome="success",
                    resource_type="teacher_assignment",
                    resource_id=str(assignment.id),
                )
            )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"msg": "Teacher already assigned to this course"}), 400
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL teacher assignment failed")
            return jsonify({"msg": "Teacher could not be assigned"}), 500
        return jsonify(
            {
                "status": "ok",
                "msg": "Teacher assigned",
                "assignment": {
                    "teacher_id": teacher.public_id or str(teacher.id),
                    "course_id": course.code,
                    "department_key": department.code,
                    "assigned_at": assignment.created_at,
                },
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@admin_bp.route("/assigned-teachers", methods=["GET"])
@jwt_required()
@role_required("Admin")
def view_assigned_teachers():
    admin_user_id = get_jwt_identity()
    if isinstance(admin_user_id, dict):
        admin_user_id = admin_user_id.get("user_id")

    department_key = get_admin_department_key(admin_user_id)
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import Course, TeacherAssignment, User

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"status": "ok", "count": 0, "assignments": []}), 200
        assignments = (
            TeacherAssignment.query.join(
                Course, TeacherAssignment.course_id == Course.id
            )
            .filter(
                TeacherAssignment.organization_id == admin.organization_id,
                Course.department_id == department.id,
            )
            .all()
        )
        result = []
        for assignment in assignments:
            teacher = db.session.get(User, assignment.teacher_id)
            course = db.session.get(Course, assignment.course_id)
            if teacher and course:
                result.append(
                    {
                        "teacher_id": teacher.public_id or str(teacher.id),
                        "course_id": course.code,
                        "department_key": department.code,
                        "assigned_at": assignment.created_at,
                    }
                )
        return jsonify(
            {"status": "ok", "count": len(result), "assignments": result}
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@admin_bp.route("/unassign-teacher", methods=["DELETE"])
@jwt_required()
@role_required("Admin")
def unassign_teacher():
    admin_user_id = get_jwt_identity()
    if isinstance(admin_user_id, dict):
        admin_user_id = admin_user_id.get("user_id")

    data = request.get_json() or {}
    teacher_id = data.get("teacher_id")
    course_id = data.get("course_id")

    if not (teacher_id and course_id):
        return jsonify({"msg": "teacher_id and course_id required"}), 422
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import AuditEvent, Course, TeacherAssignment, User

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        teacher = User.query.filter_by(
            organization_id=admin.organization_id,
            public_id=str(teacher_id),
            role="Teacher",
            department_id=department.id,
        ).first()
        course = Course.query.filter_by(
            organization_id=admin.organization_id,
            code=str(course_id),
            department_id=department.id,
        ).first()
        if not teacher or not course:
            return jsonify({"msg": "No such assignment found"}), 404
        assignment = TeacherAssignment.query.filter_by(
            organization_id=admin.organization_id,
            teacher_id=teacher.id,
            course_id=course.id,
        ).first()
        if not assignment:
            return jsonify({"msg": "No such assignment found"}), 404
        try:
            db.session.add(
                AuditEvent(
                    organization_id=admin.organization_id,
                    actor_id=admin.id,
                    action="teacher.unassigned",
                    outcome="success",
                    resource_type="teacher_assignment",
                    resource_id=str(assignment.id),
                )
            )
            db.session.delete(assignment)
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL teacher unassignment failed")
            return jsonify({"msg": "Teacher could not be unassigned"}), 500
        return jsonify({"status": "ok", "msg": "Teacher unassigned"}), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# -------------------------
# Create Student (Admin)
# -------------------------
@admin_bp.route("/create-student", methods=["POST"])
@jwt_required()
@role_required("Manager")
def create_student():
    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")

    data = request.get_json() or {}
    full_name = data.get("full_name")
    email = data.get("email")
    if "password" in data:
        return jsonify(
            {"msg": "The student sets their password through the activation email"}
        ), 422
    year_sem_id = data.get("year_sem_id")
    department_key = (
        data.get("department_key")
        if getattr(g, "user_role", None) == "Manager"
        else get_admin_department_key(admin_user_id)
    )

    if not (full_name and email and department_key):
        return jsonify({"msg": "full_name, email and department_key required"}), 422
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from uuid import UUID
        from sqlalchemy.exc import IntegrityError
        from extensions import db
        from models.relational import (
            AcademicPeriod,
            AuditEvent,
            Course,
            Enrollment,
            User,
        )

        admin, department = _relational_admin_context(department_key)
        try:
            period_id = UUID(str(year_sem_id))
        except (ValueError, TypeError):
            return jsonify({"msg": "Invalid semester/year"}), 400
        period = AcademicPeriod.query.filter_by(
            id=period_id,
            organization_id=admin.organization_id if admin else None,
            department_id=department.id if department else None,
        ).first()
        if not admin or not department or not period:
            return jsonify({"msg": "Invalid semester/year"}), 400
        if (
            not isinstance(full_name, str)
            or not isinstance(email, str)
            or not full_name.strip()
            or not email.strip()
        ):
            return jsonify(
                {"msg": "Valid name and email are required"}
            ), 422
        email = email.strip().lower()
        if User.query.filter(
            User.organization_id == admin.organization_id,
            func.lower(User.email) == email,
        ).first():
            return jsonify({"msg": "Email already exists"}), 409
        user_id = generate_unique_id(full_name)
        while User.query.filter_by(
            organization_id=admin.organization_id,
            public_id=user_id,
        ).first():
            user_id = generate_unique_id(full_name)
        student = User(
            organization_id=admin.organization_id,
            department_id=department.id,
            public_id=user_id,
            full_name=full_name.strip(),
            email=email,
            password_hash=hash_password(secrets.token_urlsafe(48)),
            role="Student",
            is_active=False,
            profile={"academic_period_id": str(period.id)},
        )
        try:
            db.session.add(student)
            db.session.flush()
            activation_token = issue_activation_token(student)
            courses = Course.query.filter_by(
                organization_id=admin.organization_id,
                department_id=department.id,
                academic_period_id=period.id,
                is_active=True,
            ).all()
            db.session.add_all(
                [
                    Enrollment(
                        organization_id=admin.organization_id,
                        student_id=student.id,
                        course_id=course.id,
                        status="active",
                    )
                    for course in courses
                ]
            )
            db.session.add(
                AuditEvent(
                    organization_id=admin.organization_id,
                    actor_id=admin.id,
                    action="student.created",
                    outcome="success",
                    resource_type="user",
                    resource_id=str(student.id),
                )
            )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"msg": "Email already exists"}), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL student creation failed")
            return jsonify({"msg": "Student could not be created"}), 500
        email_sent = deliver_account_activation(student, activation_token)
        response = jsonify({
                "status": "ok",
                "msg": (
                    "Student created; activation email sent."
                    if email_sent
                    else "Student created, but activation email delivery failed."
                ),
                "account_created": True,
                "activation_email_sent": email_sent,
                "student": {
                    "user_id": student.public_id,
                    "full_name": student.full_name,
                    "email": student.email,
                    "is_active": student.is_active,
                },
            }
        )
        return response, 201 if email_sent else 503
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@admin_bp.route("/students/import", methods=["POST"])
@jwt_required()
@role_required("Manager")
def import_students():
    if current_app.config.get("DATABASE_BACKEND") != "postgres":
        return jsonify({"error": "PostgreSQL backend is unavailable"}), 503

    upload = request.files.get("file")
    mode = request.form.get("mode")
    if not upload or mode not in {"preview", "import"}:
        return jsonify({"msg": "A CSV/XLSX file and preview or import mode are required"}), 400
    content = upload.stream.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        return jsonify({"msg": "Import file must be no larger than 5 MB"}), 413
    extension = (upload.filename or "").rsplit(".", 1)[-1].lower()
    try:
        if extension == "csv":
            text = content.decode("utf-8-sig")
            rows = list(itertools.islice(csv.DictReader(io.StringIO(text, newline="")), 501))
        elif extension == "xlsx":
            from openpyxl import load_workbook

            workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
            worksheet = workbook.active
            values = worksheet.iter_rows(values_only=True)
            headers = next(values, None)
            if headers is None:
                rows = []
            else:
                normalized_headers = [
                    str(value or "").strip().lower() for value in headers
                ]
                rows = []
                for row in values:
                    if any(value is not None and str(value).strip() for value in row):
                        rows.append(dict(zip(normalized_headers, row)))
                        if len(rows) > 500:
                            break
            workbook.close()
        else:
            return jsonify({"msg": "Only .csv and .xlsx files are supported"}), 415
    except (UnicodeDecodeError, csv.Error, OSError, ValueError):
        return jsonify({"msg": "The import file could not be read"}), 400
    except Exception:
        current_app.logger.exception("Student import file parsing failed")
        return jsonify({"msg": "The import file could not be read"}), 400

    if len(rows) > 500:
        return jsonify({"msg": "Import files may contain at most 500 student rows"}), 422
    if not rows:
        return jsonify({"msg": "The import file contains no student rows"}), 422

    from extensions import db
    from models.relational import (
        AcademicPeriod,
        AuditEvent,
        Course,
        Enrollment,
        OrganizationalUnit,
        User,
    )

    manager = db.session.get(User, getattr(g, "user_id", None))
    if not manager or not manager.organization_id:
        return jsonify({"msg": "Manager institution could not be resolved"}), 403
    departments = {
        department.code.lower(): department
        for department in OrganizationalUnit.query.filter_by(
            organization_id=manager.organization_id,
            unit_type="department",
            is_active=True,
        ).all()
    }
    periods = {
        str(period.id).lower(): period
        for period in AcademicPeriod.query.filter_by(
            organization_id=manager.organization_id,
        ).all()
    }

    normalized_rows = []
    seen_emails = set()
    for row_number, raw in enumerate(rows, start=2):
        if not isinstance(raw, dict):
            continue
        normalized = {
            str(key or "").strip().lower(): value
            for key, value in raw.items()
        }
        name_value = normalized.get("full_name", normalized.get("name"))
        full_name = str(name_value or "").strip()
        email = str(normalized.get("email") or "").strip().lower()
        department_key = str(normalized.get("department_key") or "").strip()
        period_id = str(normalized.get("year_sem_id") or "").strip()
        row_errors = []
        if not full_name or len(full_name) > 200:
            row_errors.append("full_name is required and must be at most 200 characters")
        if not _IMPORT_EMAIL_PATTERN.fullmatch(email) or len(email) > 320:
            row_errors.append("A valid email is required")
        if email in seen_emails:
            row_errors.append("Email is duplicated in this file")
        seen_emails.add(email)
        department = departments.get(department_key.lower())
        if not department:
            row_errors.append("department_key is not an active department")
        period = periods.get(period_id.lower())
        if (
            not period
            or not department
            or period.department_id != department.id
        ):
            row_errors.append("year_sem_id is not a period in the selected department")
        normalized_rows.append(
            {
                "row": row_number,
                "full_name": full_name,
                "email": email,
                "department": department,
                "period": period,
                "errors": row_errors,
            }
        )

    candidate_emails = {
        row["email"]
        for row in normalized_rows
        if row["email"] and _IMPORT_EMAIL_PATTERN.fullmatch(row["email"])
    }
    existing_emails = {
        email.lower()
        for email in db.session.scalars(
            select(func.lower(User.email)).where(
                User.organization_id == manager.organization_id,
                func.lower(User.email).in_(candidate_emails),
            )
        ).all()
    } if candidate_emails else set()
    for row in normalized_rows:
        if row["email"] in existing_emails:
            row["errors"].append("Email already exists in this institution")

    valid_rows = [row for row in normalized_rows if not row["errors"]]
    errors = [
        {"row": row["row"], "errors": row["errors"]}
        for row in normalized_rows
        if row["errors"]
    ]
    preview_rows = [
        {
            "row": row["row"],
            "full_name": row["full_name"],
            "email": row["email"],
            "department_key": row["department"].code if row["department"] else "",
            "year_sem_id": str(row["period"].id) if row["period"] else "",
            "valid": not row["errors"],
        }
        for row in normalized_rows
    ]
    if mode == "preview":
        return jsonify(
            {
                "mode": "preview",
                "total_rows": len(normalized_rows),
                "valid_rows": len(valid_rows),
                "invalid_rows": len(errors),
                "rows": preview_rows,
                "errors": errors,
            }
        ), 200
    if errors:
        return jsonify(
            {
                "msg": "Import rejected; correct all row errors and preview again",
                "imported": 0,
                "total_rows": len(normalized_rows),
                "errors": errors,
            }
        ), 422

    courses_by_period = {}
    period_ids = {row["period"].id for row in valid_rows}
    for course in Course.query.filter(
        Course.organization_id == manager.organization_id,
        Course.is_active.is_(True),
        Course.academic_period_id.in_(period_ids),
    ).all():
        courses_by_period.setdefault(course.academic_period_id, []).append(course)

    created = []
    used_public_ids = set()
    try:
        for row in valid_rows:
            public_id = generate_unique_id(row["full_name"])
            while (
                public_id in used_public_ids
                or User.query.filter_by(
                    organization_id=manager.organization_id,
                    public_id=public_id,
                ).first()
            ):
                public_id = generate_unique_id(row["full_name"])
            used_public_ids.add(public_id)
            student = User(
                organization_id=manager.organization_id,
                department_id=row["department"].id,
                public_id=public_id,
                full_name=row["full_name"],
                email=row["email"],
                password_hash=hash_password(secrets.token_urlsafe(48)),
                role="Student",
                is_active=False,
                profile={"academic_period_id": str(row["period"].id)},
            )
            db.session.add(student)
            created.append((row, student))
        db.session.flush()
        for row, student in created:
            activation_token = issue_activation_token(student)
            row["activation_token"] = activation_token
            db.session.add_all(
                [
                    Enrollment(
                        organization_id=manager.organization_id,
                        student_id=student.id,
                        course_id=course.id,
                        status="active",
                    )
                    for course in courses_by_period.get(row["period"].id, [])
                ]
            )
            db.session.add(
                AuditEvent(
                    organization_id=manager.organization_id,
                    actor_id=manager.id,
                    action="student.created",
                    outcome="success",
                    resource_type="user",
                    resource_id=str(student.id),
                    event_details={"source": "bulk_import", "row": row["row"]},
                )
            )
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("PostgreSQL student bulk import failed")
        return jsonify({"msg": "Student import failed; no rows were imported"}), 500

    email_failures = []
    sent_count = 0
    for row, student in created:
        if deliver_account_activation(student, row["activation_token"]):
            sent_count += 1
        else:
            email_failures.append({"row": row["row"], "email": student.email})
    return jsonify(
        {
            "mode": "import",
            "imported": len(created),
            "total_rows": len(normalized_rows),
            "activation_emails_sent": sent_count,
            "activation_email_failures": email_failures,
        }
    ), 201


# -------------------------
# Approve / Reject Update Requests
# -------------------------
@admin_bp.route("/update-requests", methods=["GET"])
@jwt_required()
@role_required("Admin")
def list_update_requests():
    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")
    department_key = get_admin_department_key(admin_user_id)
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import ProfileUpdateRequest, User

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        requests = (
            ProfileUpdateRequest.query.join(
                User,
                (User.id == ProfileUpdateRequest.student_id)
                & (User.organization_id == ProfileUpdateRequest.organization_id),
            )
            .filter(
                ProfileUpdateRequest.organization_id == admin.organization_id,
                ProfileUpdateRequest.status == "pending",
                User.department_id == department.id,
                User.role == "Student",
            )
            .order_by(ProfileUpdateRequest.created_at.desc())
            .all()
        )
        return jsonify(
            {
                "count": len(requests),
                "requests": [
                    {
                        "request_id": str(item.id),
                        "requester_id": student.public_id or str(student.id),
                        "requester_name": student.full_name,
                        "department_key": department.code,
                        "type": item.request_type,
                        "subject": item.subject or "",
                        "changes": item.requested_changes,
                        "reason": item.review_notes or "",
                        "status": "Pending",
                        "requested_at": item.created_at.isoformat()
                        if item.created_at
                        else None,
                    }
                    for item in requests
                    for student in [db.session.get(User, item.student_id)]
                    if student
                ],
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@admin_bp.route("/approve-request", methods=["POST"])
@jwt_required()
@role_required("Admin")
def approve_request():
    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")
    data = request.get_json() or {}
    request_id = data.get("request_id")
    if not request_id:
        return jsonify({"msg": "request_id required"}), 422

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from uuid import UUID
        from extensions import db
        from models.relational import AuditEvent, ProfileUpdateRequest, User

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        try:
            request_uuid = UUID(str(request_id))
        except ValueError:
            return jsonify({"msg": "Invalid request_id"}), 404
        profile_request = ProfileUpdateRequest.query.filter_by(
            id=request_uuid,
            organization_id=admin.organization_id,
            status="pending",
        ).with_for_update().first()
        if not profile_request:
            return jsonify({"msg": "Invalid request_id"}), 404
        student = User.query.filter_by(
            id=profile_request.student_id,
            organization_id=admin.organization_id,
            department_id=department.id,
            role="Student",
        ).first()
        if not student:
            return jsonify({"msg": "Requesting student was not found"}), 404
        if profile_request.request_type != "profile_update":
            profile_request.status = "approved"
            profile_request.reviewed_by_id = admin.id
            profile_request.reviewed_at = datetime.now(timezone.utc)
            try:
                db.session.add(
                    AuditEvent(
                        organization_id=admin.organization_id,
                        actor_id=admin.id,
                        action="student.request_approved",
                        outcome="success",
                        resource_type="profile_update_request",
                        resource_id=str(profile_request.id),
                        event_details={
                            "request_type": profile_request.request_type,
                            "subject": profile_request.subject,
                        },
                    )
                )
                db.session.commit()
            except Exception:
                db.session.rollback()
                current_app.logger.exception("Student request approval failed")
                return jsonify({"msg": "Request could not be approved"}), 500
            return jsonify({"status": "ok", "msg": "Request approved"}), 200
        changes = profile_request.requested_changes or {}
        allowed_fields = {"full_name", "phone", "address"}
        changes = {
            key: value
            for key, value in changes.items()
            if key in allowed_fields
            and isinstance(value, str)
            and value.strip()
        }
        if not changes:
            return jsonify({"msg": "Request contains no valid profile changes"}), 422
        profile = dict(student.profile or {})
        for key, value in changes.items():
            if key == "full_name":
                student.full_name = value.strip()
            else:
                profile[key] = value.strip()
        student.profile = profile
        profile_request.status = "approved"
        profile_request.reviewed_by_id = admin.id
        profile_request.reviewed_at = datetime.utcnow()
        try:
            db.session.add(
                AuditEvent(
                    organization_id=admin.organization_id,
                    actor_id=admin.id,
                    action="student.profile_update_approved",
                    outcome="success",
                    resource_type="profile_update_request",
                    resource_id=str(profile_request.id),
                )
            )
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception(
                "PostgreSQL profile update request approval failed"
            )
            return jsonify({"msg": "Request could not be approved"}), 500
        return jsonify({"status": "ok", "msg": "Request approved"}), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@admin_bp.route("/reject-request", methods=["POST"])
@jwt_required()
@role_required("Admin")
def reject_request():
    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")
    data = request.get_json() or {}
    request_id = data.get("request_id")
    reason = data.get("reason", "")

    if not request_id:
        return jsonify({"msg": "request_id required"}), 422

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from uuid import UUID
        from extensions import db
        from models.relational import AuditEvent, ProfileUpdateRequest, User

        if not isinstance(reason, str):
            return jsonify({"msg": "reason must be text"}), 422
        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        try:
            request_uuid = UUID(str(request_id))
        except ValueError:
            return jsonify({"msg": "Invalid request_id"}), 404
        profile_request = ProfileUpdateRequest.query.filter_by(
            id=request_uuid,
            organization_id=admin.organization_id,
            status="pending",
        ).with_for_update().first()
        if not profile_request:
            return jsonify({"msg": "Invalid request_id"}), 404
        student = User.query.filter_by(
            id=profile_request.student_id,
            organization_id=admin.organization_id,
            department_id=department.id,
            role="Student",
        ).first()
        if not student:
            return jsonify({"msg": "Requesting student was not found"}), 404
        profile_request.status = "rejected"
        profile_request.reviewed_by_id = admin.id
        profile_request.review_notes = reason.strip()[:500]
        profile_request.reviewed_at = datetime.utcnow()
        try:
            db.session.add(
                AuditEvent(
                    organization_id=admin.organization_id,
                    actor_id=admin.id,
                    action="student.profile_update_rejected",
                    outcome="success",
                    resource_type="profile_update_request",
                    resource_id=str(profile_request.id),
                    event_details={"reason": profile_request.review_notes},
                )
            )
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception(
                "PostgreSQL profile update request rejection failed"
            )
            return jsonify({"msg": "Request could not be rejected"}), 500
        return jsonify({"status": "ok", "msg": "Request rejected"}), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# -------------------------
# Promote Students (bulk)
# -------------------------
@admin_bp.route("/promote-students", methods=["POST"])
@jwt_required()
@role_required("Admin")
def promote_students():

    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")

    dept_key = get_admin_department_key(admin_user_id)

    data = request.get_json() or {}
    ids = data.get("ids", [])
    target_period_id = data.get("target_year_sem_id")

    if not isinstance(ids, list) or not ids or not all(isinstance(item, str) for item in ids):
        return jsonify({"msg": "No students selected"}), 400
    if not dept_key:
        return jsonify({"msg": "Admin has no assigned department"}), 403

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from uuid import UUID
        from extensions import db
        from models.relational import (
            AcademicPeriod,
            AuditEvent,
            Course,
            Enrollment,
            User,
        )

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "Admin has no assigned department"}), 403
        periods = AcademicPeriod.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
        ).order_by(AcademicPeriod.name).all()
        target_period = None
        if target_period_id:
            try:
                target_uuid = UUID(str(target_period_id))
            except ValueError:
                return jsonify({"msg": "Invalid destination period"}), 422
            target_period = next(
                (period for period in periods if period.id == target_uuid),
                None,
            )
            if not target_period:
                return jsonify(
                    {"msg": "Destination period is not in your department"}
                ), 422
        students = User.query.filter(
            User.organization_id == admin.organization_id,
            User.department_id == department.id,
            User.role == "Student",
            User.public_id.in_(set(ids)),
        ).all()
        modified_count = 0
        for student in students:
            destination = target_period
            if destination is None:
                current_period_id = (student.profile or {}).get(
                    "academic_period_id"
                )
                current_index = next(
                    (
                        index
                        for index, period in enumerate(periods)
                        if str(period.id) == str(current_period_id)
                    ),
                    None,
                )
                if current_index is None or current_index + 1 >= len(periods):
                    continue
                destination = periods[current_index + 1]
            profile = dict(student.profile or {})
            if profile.get("academic_period_id") == str(destination.id):
                continue
            profile["academic_period_id"] = str(destination.id)
            student.profile = profile
            for enrollment in Enrollment.query.filter_by(
                organization_id=admin.organization_id,
                student_id=student.id,
                status="active",
            ).all():
                course = db.session.get(Course, enrollment.course_id)
                if course and course.academic_period_id != destination.id:
                    enrollment.status = "inactive"
            for course in Course.query.filter_by(
                organization_id=admin.organization_id,
                department_id=department.id,
                academic_period_id=destination.id,
                is_active=True,
            ).all():
                enrollment = Enrollment.query.filter_by(
                    organization_id=admin.organization_id,
                    student_id=student.id,
                    course_id=course.id,
                ).first()
                if enrollment:
                    enrollment.status = "active"
                else:
                    db.session.add(
                        Enrollment(
                            organization_id=admin.organization_id,
                            student_id=student.id,
                            course_id=course.id,
                            status="active",
                        )
                    )
            db.session.add(
                AuditEvent(
                    organization_id=admin.organization_id,
                    actor_id=admin.id,
                    action="student.promoted",
                    outcome="success",
                    resource_type="user",
                    resource_id=str(student.id),
                    event_details={
                        "academic_period_id": str(destination.id)
                    },
                )
            )
            modified_count += 1
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL student promotion failed")
            return jsonify({"msg": "Students could not be promoted"}), 500
        return jsonify(
            {
                "status": "ok",
                "msg": f"Promoted {modified_count} students",
                "promoted_count": modified_count,
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# -------------------------
# Reports / Export (PDF if available)
# -------------------------
@admin_bp.route("/reports/export", methods=["GET"])
@jwt_required()
@role_required("Admin")
def export_report():
    # scope by admin's department
    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")
    department_key = get_admin_department_key(admin_user_id)
    if not department_key:
        return jsonify({"msg": "Admin has no assigned department"}), 403

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from models.relational import AcademicPeriod, Course, User

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "Admin has no assigned department"}), 403
        students_count = User.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
            role="Student",
        ).count()
        teachers_count = User.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
            role="Teacher",
        ).count()
        courses_count = Course.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
        ).count()
        years_sems = AcademicPeriod.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
        ).order_by(AcademicPeriod.name).all()
        if not REPORTLAB_AVAILABLE:
            return jsonify({"msg": "PDF generation dependency is unavailable"}), 503
        buffer = io.BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=letter)
        pdf.setFont("Helvetica", 12)
        pdf.drawString(30, 750, f"Department Report - {department.code}")
        pdf.drawString(
            30,
            735,
            f"Generated: {datetime.utcnow().isoformat()}",
        )
        pdf.drawString(30, 710, f"Students: {students_count}")
        pdf.drawString(30, 695, f"Teachers: {teachers_count}")
        pdf.drawString(30, 680, f"Courses: {courses_count}")
        y = 660
        pdf.drawString(30, y, "Years / Semesters:")
        for period in years_sems:
            y -= 15
            pdf.drawString(40, y, f"- {period.name} ({period.period_type})")
            if y < 80:
                pdf.showPage()
                y = 750
        pdf.showPage()
        pdf.save()
        buffer.seek(0)
        return send_file(
            buffer,
            as_attachment=True,
            download_name=f"{department.code}_report.pdf",
            mimetype="application/pdf",
        )
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# -------------------------
# Admin <-> Teacher messaging (simpler)
# -------------------------
@admin_bp.route("/examinations", methods=["GET", "POST"])
@jwt_required()
@role_required("Admin")
def examinations():
    from uuid import UUID
    from decimal import Decimal, InvalidOperation
    from extensions import db
    from models.relational import Assessment, AuditEvent, Course, Mark

    admin, department = _relational_admin_context()
    if not admin or not department:
        return jsonify({"msg": "No department assigned to this admin"}), 403

    if request.method == "GET":
        assessments = (
            Assessment.query.join(
                Course,
                (Course.id == Assessment.course_id)
                & (Course.organization_id == Assessment.organization_id),
            )
            .filter(
                Assessment.organization_id == admin.organization_id,
                Course.department_id == department.id,
                Assessment.status != "archived",
            )
            .order_by(Assessment.scheduled_at.desc().nullslast(), Assessment.created_at.desc())
            .all()
        )
        return jsonify(
            {
                "examinations": [
                    {
                        "id": str(item.id),
                        "name": item.name,
                        "assessment_type": item.assessment_type,
                        "course_id": str(item.course_id),
                        "total_marks": str(item.total_marks),
                        "scheduled_at": item.scheduled_at.isoformat() if item.scheduled_at else None,
                        "due_on": item.due_on.isoformat() if item.due_on else None,
                        "duration_minutes": item.duration_minutes,
                        "instructions": item.instructions or "",
                        "status": item.status,
                        "published_at": item.published_at.isoformat() if item.published_at else None,
                    }
                    for item in assessments
                ]
            }
        ), 200

    data = request.get_json(silent=True) or {}
    course_id = data.get("course_id")
    name = data.get("name")
    if not course_id or not isinstance(name, str) or not name.strip():
        return jsonify({"msg": "course_id and name are required"}), 422
    try:
        course_uuid = UUID(str(course_id))
        total_marks = Decimal(str(data.get("total_marks")))
    except (ValueError, TypeError, InvalidOperation):
        return jsonify({"msg": "course_id and total_marks must be valid"}), 422
    if not total_marks.is_finite() or total_marks <= 0:
        return jsonify({"msg": "total_marks must be positive and finite"}), 422
    course = Course.query.filter_by(
        id=course_uuid,
        organization_id=admin.organization_id,
        department_id=department.id,
        is_active=True,
    ).first()
    if not course:
        return jsonify({"msg": "Course not found or unauthorized"}), 404
    scheduled_at = None
    if data.get("scheduled_at"):
        try:
            scheduled_at = datetime.fromisoformat(str(data["scheduled_at"]).replace("Z", "+00:00"))
            if scheduled_at.tzinfo is None:
                scheduled_at = scheduled_at.replace(tzinfo=timezone.utc)
        except ValueError:
            return jsonify({"msg": "scheduled_at must use ISO-8601"}), 422
    duration = data.get("duration_minutes")
    if duration is not None:
        try:
            duration = int(duration)
        except (TypeError, ValueError):
            return jsonify({"msg": "duration_minutes must be a positive integer"}), 422
        if duration <= 0:
            return jsonify({"msg": "duration_minutes must be a positive integer"}), 422
    existing = Assessment.query.filter_by(
        organization_id=admin.organization_id,
        course_id=course.id,
        name=name.strip(),
    ).first()
    if existing:
        return jsonify({"msg": "An examination with this name already exists for the course"}), 409
    assessment = Assessment(
        organization_id=admin.organization_id,
        course_id=course.id,
        created_by_id=admin.id,
        name=name.strip(),
        assessment_type=str(data.get("assessment_type") or "examination").strip().lower(),
        total_marks=total_marks,
        scheduled_at=scheduled_at,
        duration_minutes=duration,
        instructions=str(data.get("instructions") or "").strip()[:2000],
        status="scheduled" if scheduled_at else "draft",
    )
    db.session.add(assessment)
    db.session.flush()
    db.session.add(
        AuditEvent(
            organization_id=admin.organization_id,
            actor_id=admin.id,
            action="examination.created",
            outcome="success",
            resource_type="assessment",
            resource_id=str(assessment.id),
        )
    )
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Examination creation failed")
        return jsonify({"msg": "Examination could not be created"}), 500
    return jsonify({"status": "ok", "examination_id": str(assessment.id)}), 201


@admin_bp.route("/examinations/<examination_id>/publish", methods=["POST"])
@jwt_required()
@role_required("Admin")
def publish_examination(examination_id):
    from uuid import UUID
    from extensions import db
    from models.relational import Assessment, AuditEvent, Course

    admin, department = _relational_admin_context()
    if not admin or not department:
        return jsonify({"msg": "No department assigned to this admin"}), 403
    try:
        examination_uuid = UUID(str(examination_id))
    except (ValueError, TypeError):
        return jsonify({"msg": "Invalid examination_id"}), 422
    assessment = (
        Assessment.query.join(
            Course,
            (Course.id == Assessment.course_id)
            & (Course.organization_id == Assessment.organization_id),
        )
        .filter(
            Assessment.id == examination_uuid,
            Assessment.organization_id == admin.organization_id,
            Course.department_id == department.id,
        )
        .with_for_update()
        .first()
    )
    if not assessment:
        return jsonify({"msg": "Examination not found or unauthorized"}), 404
    if assessment.status == "published":
        return jsonify({"status": "ok", "published": True, "examination_id": str(assessment.id)}), 200
    assessment.status = "published"
    assessment.published_at = datetime.now(timezone.utc)
    db.session.add(
        AuditEvent(
            organization_id=admin.organization_id,
            actor_id=admin.id,
            action="examination.published",
            outcome="success",
            resource_type="assessment",
            resource_id=str(assessment.id),
        )
    )
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Examination publication failed")
        return jsonify({"msg": "Examination could not be published"}), 500
    return jsonify({"status": "ok", "published": True, "examination_id": str(assessment.id)}), 200


@admin_bp.route("/examinations/<examination_id>/archive", methods=["POST"])
@jwt_required()
@role_required("Admin")
def archive_examination(examination_id):
    from uuid import UUID
    from extensions import db
    from models.relational import Assessment, Course

    admin, department = _relational_admin_context()
    if not admin or not department:
        return jsonify({"msg": "No department assigned to this admin"}), 403
    try:
        examination_uuid = UUID(str(examination_id))
    except (ValueError, TypeError):
        return jsonify({"msg": "Invalid examination_id"}), 422
    assessment = (
        Assessment.query.join(Course, Course.id == Assessment.course_id)
        .filter(
            Assessment.id == examination_uuid,
            Assessment.organization_id == admin.organization_id,
            Course.department_id == department.id,
        )
        .with_for_update()
        .first()
    )
    if not assessment:
        return jsonify({"msg": "Examination not found or unauthorized"}), 404
    assessment.status = "archived"
    db.session.commit()
    return jsonify({"status": "ok", "archived": True}), 200


@admin_bp.route("/messages/send", methods=["POST"])
@jwt_required()
@role_required("Admin")
def send_message():
    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")
    data = request.get_json() or {}
    to_user_id = data.get("to_user_id")
    subject = data.get("subject", "")
    body = data.get("body", "")

    if not isinstance(to_user_id, str) or not isinstance(body, str) or not body.strip():
        return jsonify({"msg": "to_user_id and body required"}), 422
    subject = subject.strip() if isinstance(subject, str) else ""
    body = body.strip()
    if len(subject) > 160 or len(body) > 5000:
        return jsonify({"msg": "Subject or message is too long"}), 422
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import DirectMessage, User

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        recipient = User.query.filter(
            User.organization_id == admin.organization_id,
            User.department_id == department.id,
            User.public_id == to_user_id,
            User.role.in_(("Teacher", "Student")),
            User.is_active.is_(True),
        ).first()
        if not recipient:
            return jsonify({"msg": "Recipient is not in your department"}), 404
        direct_message = DirectMessage(
            organization_id=admin.organization_id,
            sender_id=admin.id,
            receiver_id=recipient.id,
            subject=subject,
            content=body,
        )
        try:
            db.session.add(direct_message)
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL admin message could not be sent")
            return jsonify({"msg": "Message could not be sent"}), 500
        return jsonify({"status": "ok", "msg": "Message sent"}), 201
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@admin_bp.route("/messages/inbox", methods=["GET"])
@jwt_required()
@role_required("Admin")
def messages_inbox():
    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import DirectMessage, User

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        messages = DirectMessage.query.filter(
            DirectMessage.organization_id == admin.organization_id,
            (DirectMessage.sender_id == admin.id)
            | (DirectMessage.receiver_id == admin.id),
        ).order_by(DirectMessage.created_at.desc()).limit(50).all()
        payload = []
        for message in messages:
            sent = message.sender_id == admin.id
            contact = db.session.get(
                User,
                message.receiver_id if sent else message.sender_id,
            )
            payload.append(
                {
                    "message_id": str(message.id),
                    "from_user_id": admin.public_id
                    if sent
                    else contact.public_id or str(contact.id)
                    if contact
                    else None,
                    "to_user_id": contact.public_id or str(contact.id)
                    if sent and contact
                    else admin.public_id or str(admin.id),
                    "subject": message.subject or "",
                    "body": message.content,
                    "status": "read" if message.read_at else "unread",
                    "sent_at": message.created_at.isoformat()
                    if message.created_at
                    else None,
                    "direction": "sent" if sent else "received",
                    "contact_name": (
                        contact.full_name or contact.email or contact.public_id
                    )
                    if contact
                    else "Unknown",
                }
            )
        return jsonify({"count": len(payload), "messages": payload}), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@admin_bp.route("/students", methods=["GET"])
@jwt_required()
@role_required("Admin")
def get_students():

    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")

    dept_key = get_admin_department_key(admin_user_id)
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from models.relational import AcademicPeriod, User

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        students = User.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
            role="Student",
        ).order_by(User.full_name).all()
        periods = AcademicPeriod.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
        ).all()
        return jsonify(
            {
                "status": "ok",
                "students": [
                    {
                        "user_id": student.public_id or str(student.id),
                        "full_name": student.full_name,
                        "email": student.email,
                        "year_sem_id": (student.profile or {}).get(
                            "academic_period_id"
                        ),
                        "is_active": student.is_active,
                        "created_at": student.created_at.isoformat()
                        if student.created_at
                        else None,
                        "department_key": department.code,
                        "department_name": department.name,
                    }
                    for student in students
                ],
                "years_sems": [
                    {
                        "_id": str(period.id),
                        "name": period.name,
                        "type": period.period_type,
                    }
                    for period in periods
                ],
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@admin_bp.route("/toggle-student", methods=["PUT"])
@jwt_required()
@role_required("Admin")
def toggle_student():

    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")

    dept_key = get_admin_department_key(admin_user_id)

    data = request.get_json(silent=True) or {}
    user_id = data.get("student_id")
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import AuditEvent, User

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        student = User.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
            public_id=str(user_id),
            role="Student",
        ).first()
        if not student:
            return jsonify({"msg": "Student not found"}), 404
        student.is_active = not student.is_active
        try:
            if not student.is_active:
                revoke_user_sessions(student.id)
            db.session.add(
                AuditEvent(
                    organization_id=student.organization_id,
                    actor_id=admin.id,
                    action="student.status_changed",
                    outcome="success",
                    resource_type="user",
                    resource_id=str(student.id),
                    event_details={"is_active": student.is_active},
                )
            )
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL student status update failed")
            return jsonify({"msg": "Student status could not be updated"}), 500
        return jsonify({"status": "ok", "is_active": student.is_active}), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@admin_bp.route("/students/<student_id>", methods=["PUT"])
@jwt_required()
@role_required("Admin")
def update_student(student_id):

    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")

    dept_key = get_admin_department_key(admin_user_id)

    data = request.get_json() or {}

    full_name = data.get("full_name")
    email = data.get("email")
    year_sem_id = data.get("year_sem_id")
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from uuid import UUID
        from sqlalchemy.exc import IntegrityError
        from extensions import db
        from models.relational import (
            AcademicPeriod,
            AuditEvent,
            Course,
            Enrollment,
            User,
        )

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        student = User.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
            public_id=str(student_id),
            role="Student",
        ).first()
        if not student:
            return jsonify({"msg": "Student not found"}), 404
        changes = {}
        if full_name is not None:
            if not isinstance(full_name, str) or not full_name.strip():
                return jsonify({"msg": "A valid full_name is required"}), 422
            student.full_name = full_name.strip()
            changes["full_name"] = student.full_name
        if email is not None:
            if not isinstance(email, str) or "@" not in email:
                return jsonify({"msg": "A valid email is required"}), 422
            email = email.strip().lower()
            existing = User.query.filter(
                User.organization_id == student.organization_id,
                User.email == email,
                User.id != student.id,
            ).first()
            if existing:
                return jsonify({"msg": "Email already exists"}), 409
            student.email = email
            changes["email"] = email
        if year_sem_id:
            try:
                period_id = UUID(str(year_sem_id))
            except ValueError:
                return jsonify({"msg": "Invalid semester/year"}), 400
            period = AcademicPeriod.query.filter_by(
                id=period_id,
                organization_id=student.organization_id,
                department_id=department.id,
            ).first()
            if not period:
                return jsonify({"msg": "Invalid semester/year"}), 400
            previous_period = (student.profile or {}).get("academic_period_id")
            if previous_period != str(period.id):
                current_profile = dict(student.profile or {})
                current_profile["academic_period_id"] = str(period.id)
                student.profile = current_profile
                changes["academic_period_id"] = str(period.id)
                for enrollment in Enrollment.query.filter_by(
                    organization_id=student.organization_id,
                    student_id=student.id,
                    status="active",
                ).all():
                    course = db.session.get(Course, enrollment.course_id)
                    if course and course.academic_period_id != period.id:
                        enrollment.status = "inactive"
                for course in Course.query.filter_by(
                    organization_id=student.organization_id,
                    department_id=department.id,
                    academic_period_id=period.id,
                    is_active=True,
                ).all():
                    enrollment = Enrollment.query.filter_by(
                        organization_id=student.organization_id,
                        student_id=student.id,
                        course_id=course.id,
                    ).first()
                    if enrollment:
                        enrollment.status = "active"
                    else:
                        db.session.add(
                            Enrollment(
                                organization_id=student.organization_id,
                                student_id=student.id,
                                course_id=course.id,
                                status="active",
                            )
                        )
        if not changes:
            return jsonify({"msg": "No valid fields to update"}), 400
        try:
            db.session.add(
                AuditEvent(
                    organization_id=student.organization_id,
                    actor_id=admin.id,
                    action="student.updated",
                    outcome="success",
                    resource_type="user",
                    resource_id=str(student.id),
                    event_details={"updated_fields": list(changes)},
                )
            )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"msg": "Email already exists"}), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL student update failed")
            return jsonify({"msg": "Student could not be updated"}), 500
        return jsonify(
            {"status": "ok", "msg": "Student updated successfully"}
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@admin_bp.route("/students/<student_id>", methods=["DELETE"])
@jwt_required()
@role_required("Admin")
def delete_student(student_id):

    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")

    dept_key = get_admin_department_key(admin_user_id)
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import AuditEvent, User

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        student = User.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
            public_id=str(student_id),
            role="Student",
        ).first()
        if not student:
            return jsonify({"msg": "Student not found"}), 404
        student.is_active = False
        try:
            revoke_user_sessions(student.id)
            db.session.add(
                AuditEvent(
                    organization_id=student.organization_id,
                    actor_id=admin.id,
                    action="student.deactivated",
                    outcome="success",
                    resource_type="user",
                    resource_id=str(student.id),
                )
            )
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL student deactivation failed")
            return jsonify({"msg": "Student could not be deactivated"}), 500
        return jsonify(
            {"status": "ok", "msg": "Student deactivated successfully"}
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@admin_bp.route("/change-student-password", methods=["PUT"])
@jwt_required()
@role_required("Admin")
def change_student_password():

    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")

    dept_key = get_admin_department_key(admin_user_id)

    data = request.get_json()

    student_id = data.get("student_id")
    password = data.get("password")

    if not student_id or not password:
        return jsonify({"msg": "Missing fields"}), 400
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import AuditEvent, User

        if not isinstance(password, str) or len(password) < 8:
            return jsonify({"msg": "Password must be at least 8 characters"}), 422
        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        student = User.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
            public_id=str(student_id),
            role="Student",
        ).first()
        if not student:
            return jsonify({"msg": "Student not found"}), 404
        student.password_hash = hash_password(password)
        try:
            revoke_user_sessions(student.id)
            db.session.add(
                AuditEvent(
                    organization_id=student.organization_id,
                    actor_id=admin.id,
                    action="student.password_changed",
                    outcome="success",
                    resource_type="user",
                    resource_id=str(student.id),
                )
            )
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL student password update failed")
            return jsonify({"msg": "Password could not be updated"}), 500
        return jsonify({"status": "ok", "msg": "Password updated"}), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# -------------------------
# Create Teacher (Admin)
# -------------------------
@admin_bp.route("/create-teacher", methods=["POST"])
@jwt_required()
@role_required("Manager")
def create_teacher():

    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")

    data = request.get_json() or {}

    full_name = data.get("full_name")
    email = data.get("email")
    if "password" in data:
        return jsonify(
            {"msg": "The teacher sets their password through the activation email"}
        ), 422
    try:
        max_load = int(data.get("max_load", 6))
    except (TypeError, ValueError):
        return jsonify({"msg": "max_load must be an integer"}), 422

    department_key = (
        data.get("department_key")
        if getattr(g, "user_role", None) == "Manager"
        else get_admin_department_key(admin_user_id)
    )

    if not (full_name and email and department_key):
        return jsonify({"msg": "full_name, email and department_key required"}), 422
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from sqlalchemy.exc import IntegrityError
        from extensions import db
        from models.relational import AuditEvent, User

        admin, department = _relational_admin_context(department_key)
        if not admin or not department or department.code != department_key:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        if (
            not isinstance(full_name, str)
            or not isinstance(email, str)
            or not full_name.strip()
            or not email.strip()
            or max_load < 1
        ):
            return jsonify(
                {"msg": "Valid name, email, and max_load are required"}
            ), 422
        email = email.strip().lower()
        if User.query.filter(
            User.organization_id == admin.organization_id,
            func.lower(User.email) == email,
        ).first():
            return jsonify({"msg": "Email already exists"}), 409
        teacher_id = generate_unique_id(full_name)
        while User.query.filter_by(
            organization_id=admin.organization_id,
            public_id=teacher_id,
        ).first():
            teacher_id = generate_unique_id(full_name)
        teacher = User(
            organization_id=admin.organization_id,
            department_id=department.id,
            public_id=teacher_id,
            full_name=full_name.strip(),
            email=email,
            password_hash=hash_password(secrets.token_urlsafe(48)),
            role="Teacher",
            is_active=False,
            profile={"max_load": max_load},
        )
        try:
            db.session.add(teacher)
            db.session.flush()
            activation_token = issue_activation_token(teacher)
            db.session.add(
                AuditEvent(
                    organization_id=admin.organization_id,
                    actor_id=admin.id,
                    action="teacher.created",
                    outcome="success",
                    resource_type="user",
                    resource_id=str(teacher.id),
                )
            )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"msg": "Email already exists"}), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL teacher creation failed")
            return jsonify({"msg": "Teacher could not be created"}), 500
        email_sent = deliver_account_activation(teacher, activation_token)
        response = jsonify({
                "status": "ok",
                "msg": (
                    "Teacher created; activation email sent."
                    if email_sent
                    else "Teacher created, but activation email delivery failed."
                ),
                "account_created": True,
                "activation_email_sent": email_sent,
                "teacher": {
                    "teacher_id": teacher.public_id,
                    "full_name": teacher.full_name,
                    "email": teacher.email,
                    "is_active": teacher.is_active,
                },
            }
        )
        return response, 201 if email_sent else 503
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# -------------------------
# Get Teachers (Admin)
# -------------------------
@admin_bp.route("/teachers", methods=["GET"])
@jwt_required()
@role_required("Admin")
def get_teachers():

    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")

    dept_key = get_admin_department_key(admin_user_id)
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from models.relational import TeacherAssignment, User

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        teachers = User.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
            role="Teacher",
        ).order_by(User.full_name).all()
        return jsonify(
            [
                {
                    "user_id": teacher.public_id or str(teacher.id),
                    "full_name": teacher.full_name,
                    "email": teacher.email,
                    "created_at": teacher.created_at.isoformat()
                    if teacher.created_at
                    else None,
                    "is_active": teacher.is_active,
                    "max_load": (teacher.profile or {}).get("max_load", 6),
                    "department_name": department.name,
                    "courses_assigned": TeacherAssignment.query.filter_by(
                        organization_id=admin.organization_id,
                        teacher_id=teacher.id,
                    ).count(),
                }
                for teacher in teachers
            ]
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# -------------------------
# Toggle Teacher Status
# -------------------------
@admin_bp.route("/toggle-teacher", methods=["PUT"])
@jwt_required()
@role_required("Admin")
def toggle_teacher():

    data = request.get_json(silent=True) or {}

    teacher_id = data.get("teacher_id")
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import AuditEvent, User

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        teacher = User.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
            public_id=str(teacher_id),
            role="Teacher",
        ).first()
        if not teacher:
            return jsonify({"msg": "Teacher not found"}), 404
        teacher.is_active = not teacher.is_active
        try:
            if not teacher.is_active:
                revoke_user_sessions(teacher.id)
            db.session.add(
                AuditEvent(
                    organization_id=teacher.organization_id,
                    actor_id=admin.id,
                    action="teacher.status_changed",
                    outcome="success",
                    resource_type="user",
                    resource_id=str(teacher.id),
                    event_details={"is_active": teacher.is_active},
                )
            )
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL teacher status update failed")
            return jsonify({"msg": "Teacher status could not be updated"}), 500
        return jsonify({"status": "ok", "is_active": teacher.is_active}), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# -------------------------
# Teacher Details
# -------------------------
@admin_bp.route("/teacher/<teacher_id>", methods=["GET"])
@jwt_required()
@role_required("Admin")
def teacher_details(teacher_id):
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import Course, TeacherAssignment, User

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        teacher = User.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
            public_id=str(teacher_id),
            role="Teacher",
        ).first()
        if not teacher:
            return jsonify({"msg": "Teacher not found"}), 404

        courses = (
            db.session.query(Course)
            .join(
                TeacherAssignment,
                (TeacherAssignment.course_id == Course.id)
                & (TeacherAssignment.organization_id == Course.organization_id),
            )
            .filter(
                TeacherAssignment.organization_id == admin.organization_id,
                TeacherAssignment.teacher_id == teacher.id,
                Course.department_id == department.id,
            )
            .order_by(Course.name)
            .all()
        )
        return jsonify(
            {
                "teacher": {
                    "user_id": teacher.public_id or str(teacher.id),
                    "full_name": teacher.full_name,
                    "email": teacher.email,
                    "role": teacher.role,
                    "department_key": department.code,
                    "department_id": str(department.id),
                    "department_name": department.name,
                    "is_active": teacher.is_active,
                    "max_load": (teacher.profile or {}).get("max_load", 6),
                    "created_at": teacher.created_at,
                    "profile": teacher.profile or {},
                },
                "courses": [
                    {
                        "course_id": course.code,
                        "course_name": course.name,
                        "name": course.name,
                        "code": course.code,
                        "department_key": department.code,
                        "description": course.description,
                        "credits": course.credits,
                        "is_active": course.is_active,
                    }
                    for course in courses
                ],
                "teaching_load": {
                    "courses": len(courses),
                    "max": (teacher.profile or {}).get("max_load", 6),
                },
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# -------------------------
# Teacher Statistics
# -------------------------
@admin_bp.route("/teacher-stats", methods=["GET"])
@jwt_required()
@role_required("Admin")
def teacher_stats():
    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")

    dept_key = get_admin_department_key(admin_user_id)

    if not dept_key:
        return jsonify({"msg": "No department assigned"}), 403

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import Course, TeacherAssignment, User

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned"}), 403
        total = User.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
            role="Teacher",
        ).count()
        assigned = (
            db.session.query(TeacherAssignment.teacher_id)
            .join(
                Course,
                (Course.id == TeacherAssignment.course_id)
                & (Course.organization_id == TeacherAssignment.organization_id),
            )
            .filter(
                TeacherAssignment.organization_id == admin.organization_id,
                Course.department_id == department.id,
            )
            .distinct()
            .count()
        )
        return jsonify(
            {
                "total_teachers": total,
                "assigned_teachers": assigned,
                "unassigned_teachers": max(total - assigned, 0),
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# -------------------------
# Get Courses (Admin)
# -------------------------
@admin_bp.route("/courses", methods=["GET"])
@jwt_required()
@role_required("Admin")
def get_courses():

    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")

    dept_key = get_admin_department_key(admin_user_id)
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from models.relational import AcademicPeriod, Course, TeacherAssignment

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        courses = Course.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
        ).order_by(Course.name).all()
        periods = {
            period.id: period
            for period in AcademicPeriod.query.filter_by(
                organization_id=admin.organization_id,
                department_id=department.id,
            ).all()
        }
        return jsonify(
            {
                "status": "ok",
                "courses": [
                    {
                        "course_id": course.code,
                        "name": course.name,
                        "code": course.code,
                        "year_sem_name": periods[course.academic_period_id].name
                        if course.academic_period_id in periods
                        else None,
                        "created_at": course.created_at.isoformat()
                        if course.created_at
                        else None,
                        "teachers_assigned": TeacherAssignment.query.filter_by(
                            organization_id=admin.organization_id,
                            course_id=course.id,
                        ).count(),
                    }
                    for course in courses
                ],
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# -------------------------
# Update Teacher (Admin)
# -------------------------
@admin_bp.route("/update-teacher", methods=["PUT"])
@jwt_required()
@role_required("Admin")
def update_teacher():

    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")

    dept_key = get_admin_department_key(admin_user_id)

    data = request.get_json() or {}

    teacher_id = data.get("teacher_id")
    full_name = data.get("full_name")
    email = data.get("email")
    max_load = data.get("max_load")

    if not teacher_id:
        return jsonify({"msg": "teacher_id required"}), 422
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from sqlalchemy.exc import IntegrityError
        from extensions import db
        from models.relational import AuditEvent, User

        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        teacher = User.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
            public_id=str(teacher_id),
            role="Teacher",
        ).first()
        if not teacher:
            return jsonify({"msg": "Teacher not found"}), 404
        updated_fields = []
        if full_name is not None:
            if not isinstance(full_name, str) or not full_name.strip():
                return jsonify({"msg": "A valid full_name is required"}), 422
            teacher.full_name = full_name.strip()
            updated_fields.append("full_name")
        if email is not None:
            if not isinstance(email, str) or "@" not in email:
                return jsonify({"msg": "A valid email is required"}), 422
            email = email.strip().lower()
            existing = User.query.filter(
                User.organization_id == teacher.organization_id,
                User.email == email,
                User.id != teacher.id,
            ).first()
            if existing:
                return jsonify({"msg": "Email already exists"}), 409
            teacher.email = email
            updated_fields.append("email")
        if max_load is not None:
            try:
                parsed_max_load = int(max_load)
            except (TypeError, ValueError):
                return jsonify({"msg": "max_load must be an integer"}), 422
            if parsed_max_load < 1:
                return jsonify({"msg": "max_load must be positive"}), 422
            profile = dict(teacher.profile or {})
            profile["max_load"] = parsed_max_load
            teacher.profile = profile
            updated_fields.append("max_load")
        if not updated_fields:
            return jsonify({"msg": "No valid fields to update"}), 400
        try:
            db.session.add(
                AuditEvent(
                    organization_id=teacher.organization_id,
                    actor_id=admin.id,
                    action="teacher.updated",
                    outcome="success",
                    resource_type="user",
                    resource_id=str(teacher.id),
                    event_details={"updated_fields": updated_fields},
                )
            )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"msg": "Email already exists"}), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL teacher update failed")
            return jsonify({"msg": "Teacher could not be updated"}), 500
        return jsonify(
            {"status": "ok", "msg": "Teacher updated successfully"}
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503
    
    
@admin_bp.route("/change-teacher-password", methods=["PUT"])
@jwt_required()
@role_required("Admin")
def change_teacher_password():

    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")

    dept_key = get_admin_department_key(admin_user_id)

    data = request.get_json(silent=True) or {}
    teacher_id = data.get("teacher_id")
    password = data.get("password")

    if not teacher_id or not password:
        return jsonify({"msg": "Missing fields"}), 400
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import AuditEvent, User

        if not isinstance(password, str) or len(password) < 8:
            return jsonify({"msg": "Password must be at least 8 characters"}), 422
        admin, department = _relational_admin_context()
        if not admin or not department:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        teacher = User.query.filter_by(
            organization_id=admin.organization_id,
            department_id=department.id,
            public_id=str(teacher_id),
            role="Teacher",
        ).first()
        if not teacher:
            return jsonify({"msg": "Teacher not found"}), 404
        teacher.password_hash = hash_password(password)
        try:
            revoke_user_sessions(teacher.id)
            db.session.add(
                AuditEvent(
                    organization_id=teacher.organization_id,
                    actor_id=admin.id,
                    action="teacher.password_changed",
                    outcome="success",
                    resource_type="user",
                    resource_id=str(teacher.id),
                )
            )
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL teacher password update failed")
            return jsonify({"msg": "Password could not be updated"}), 500
        return jsonify({"status": "ok", "msg": "Password updated"}), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503
