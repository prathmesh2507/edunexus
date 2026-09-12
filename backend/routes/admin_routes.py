# backend/routes/admin_routes.py
from flask import Blueprint, current_app, g, request, jsonify, send_file
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from extensions import mongo
from middleware.auth_middleware import role_required
from datetime import datetime
from bson import ObjectId
import io, json, random, string

# utilities from your project
from utils.id_generator import generate_unique_id
from utils.security import hash_password
from services.auth_service import revoke_user_sessions

# try to import reportlab for PDF export, optional
try:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    REPORTLAB_AVAILABLE = True
except Exception:
    REPORTLAB_AVAILABLE = False

admin_bp = Blueprint("admin_bp", __name__)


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
    dept = mongo.db.departments.find_one({"assigned_admin": user_id})
    return dept.get("department_key") if dept else None


def _relational_admin_context():
    from extensions import db
    from models.relational import OrganizationalUnit, User

    admin = db.session.get(User, getattr(g, "user_id", None))
    if not admin or not admin.organization_id:
        return None, None
    department = None
    if admin.department_id:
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

    # 🔥 FETCH DEPARTMENT NAME
    dept = mongo.db.departments.find_one(
        {"department_key": dept_key}, {"_id": 0, "name": 1}
    )

    dept_name = dept.get("name") if dept else "Unknown"
    total_students = mongo.db.users.count_documents(
        {"role": "Student", "department_key": dept_key}
    )
    total_teachers = mongo.db.users.count_documents(
        {"role": "Teacher", "department_key": dept_key}
    )
    total_courses = mongo.db.courses.count_documents({"department_key": dept_key})
    pending_requests = mongo.db.update_requests.count_documents(
        {"department_key": dept_key, "status": "Pending"}
    )
    years_sems = list(
        mongo.db.years_sems.find({"department_key": dept_key}, {"_id": 0})
    )

    # attendance overview placeholder (to be calculated using attendance collection when exists)
    attendance_avg = mongo.db.attendance.aggregate(
        [
            {"$match": {"department_key": dept_key}},
            {"$group": {"_id": None, "avg": {"$avg": "$present_percent"}}},
        ]
    )
    attendance_avg_val = None
    try:
        attendance_avg_val = list(attendance_avg)[0]["avg"]
    except Exception:
        attendance_avg_val = None

    stats = {
        "department_key": dept_key,
        "department_name": dept_name,
        "total_students": total_students,
        "total_teachers": total_teachers,
        "total_courses": total_courses,
        "pending_requests": pending_requests,
        "attendance_avg": attendance_avg_val,
        "years_sems": years_sems,
    }
    return jsonify({"status": "ok", "stats": stats}), 200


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

    department = mongo.db.departments.find_one({"department_key": department_key})
    if not department:
        return jsonify({"msg": "Invalid department_key"}), 404
    if mongo.db.years_sems.find_one({
        "department_key": department_key,
        "name": name.strip(),
        "type": type_,
    }):
        return jsonify({"msg": "Academic period already exists"}), 409

    year_sem = {
        "department_key": department_key,
        "name": name.strip(),
        "type": type_,
        "start_month": start_month,
        "end_month": end_month,
        "created_at": datetime.utcnow(),
    }
    mongo.db.years_sems.insert_one(year_sem)
    mongo.db.logs.insert_one(
        {
            "action": f"{type_.capitalize()} Created (Admin)",
            "department_key": department_key,
            "name": name,
            "by": admin_user_id,
            "timestamp": datetime.utcnow(),
        }
    )
    return jsonify({
        "status": "ok",
        "msg": f'{type_.capitalize()} "{name.strip()}" created',
        "data": {key: value for key, value in year_sem.items() if key != "_id"},
    }), 201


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

    if year_sem_name and not mongo.db.years_sems.find_one({
        "department_key": department_key,
        "name": year_sem_name,
    }):
        return jsonify({"msg": "Academic period does not exist in your department"}), 422

    while True:
        code = generate_course_code(name)
        if not mongo.db.courses.find_one({"code": code}):
            break

    # generate a short course_id
    course_id = "CRS-" + "".join(
        random.choices(string.ascii_uppercase + string.digits, k=6)
    )
    course = {
        "course_id": course_id,
        "name": name,
        "code": code,
        "department_key": department_key,
        "year_sem_name": year_sem_name,
        "created_at": datetime.utcnow(),
    }
    mongo.db.courses.insert_one(course)
    mongo.db.logs.insert_one(
        {
            "action": "Course Created",
            "course_id": course_id,
            "department_key": department_key,
            "by": admin_user_id,
            "timestamp": datetime.utcnow(),
        }
    )
    return jsonify({"status": "ok", "msg": "Course created", "course": course}), 201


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

    # ✅ NOW VALIDATE COURSE (AFTER VARIABLES EXIST)
    course = mongo.db.courses.find_one({"course_id": course_id})
    if not course or course.get("department_key") != department_key:
        return jsonify({"msg": "Invalid course for your department"}), 400

    # Prevent duplicates
    if mongo.db.teacher_assignments.find_one(
        {"teacher_id": teacher_id, "course_id": course_id}
    ):
        return jsonify({"msg": "Teacher already assigned to this course"}), 400

    # 🔥 WORKLOAD PROTECTION
    count = mongo.db.teacher_assignments.count_documents({"teacher_id": teacher_id})

    teacher = mongo.db.users.find_one({
        "user_id": teacher_id,
        "role": "Teacher",
        "department_key": department_key,
        "is_active": {"$ne": False},
    })
    if not teacher:
        return jsonify({"msg": "Invalid or inactive teacher for your department"}), 400

    max_load = teacher.get("max_load", 6)

    if count >= max_load:
        return (
            jsonify({"msg": f"Teacher workload exceeded (max {max_load} courses)"}),
            400,
        )

    assignment = {
        "teacher_id": teacher_id,
        "course_id": course_id,
        "department_key": department_key,
        "assigned_at": datetime.utcnow(),
    }

    mongo.db.teacher_assignments.insert_one(assignment)
    mongo.db.logs.insert_one(
        {
            "action": "Teacher Assigned",
            "teacher_id": teacher_id,
            "course_id": course_id,
            "by": admin_user_id,
            "timestamp": datetime.utcnow(),
        }
    )

    return (
        jsonify({"status": "ok", "msg": "Teacher assigned", "assignment": assignment}),
        200,
    )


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

    assignments = list(
        mongo.db.teacher_assignments.find(
            {"department_key": department_key}, {"_id": 0}
        )
    )

    return (
        jsonify(
            {"status": "ok", "count": len(assignments), "assignments": assignments}
        ),
        200,
    )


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

    res = mongo.db.teacher_assignments.delete_one(
        {
            "teacher_id": teacher_id,
            "course_id": course_id,
            "department_key": get_admin_department_key(admin_user_id),
        }
    )
    if res.deleted_count == 0:
        return jsonify({"msg": "No such assignment found"}), 404

    mongo.db.logs.insert_one(
        {
            "action": "Teacher Unassigned",
            "teacher_id": teacher_id,
            "course_id": course_id,
            "by": admin_user_id,
            "timestamp": datetime.utcnow(),
        }
    )

    return jsonify({"status": "ok", "msg": "Teacher unassigned"}), 200


# -------------------------
# Create Student (Admin)
# -------------------------
@admin_bp.route("/create-student", methods=["POST"])
@jwt_required()
@role_required("Admin")
def create_student():
    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")

    data = request.get_json() or {}
    full_name = data.get("full_name")
    email = data.get("email")
    password = data.get("password", "changeme123")  # default password
    year_sem_id = data.get("year_sem_id")
    department_key = get_admin_department_key(admin_user_id)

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

        admin, department = _relational_admin_context()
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
            or not isinstance(password, str)
            or not full_name.strip()
            or not email.strip()
            or len(password) < 8
        ):
            return jsonify(
                {"msg": "Valid name, email, and password are required"}
            ), 422
        email = email.strip().lower()
        if User.query.filter_by(
            organization_id=admin.organization_id,
            email=email,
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
            password_hash=hash_password(password),
            role="Student",
            is_active=True,
            profile={"academic_period_id": str(period.id)},
        )
        try:
            db.session.add(student)
            db.session.flush()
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
        return jsonify(
            {
                "status": "ok",
                "msg": "Student created",
                "student": {
                    "user_id": student.public_id,
                    "full_name": student.full_name,
                    "email": student.email,
                },
            }
        ), 201

    if not mongo.db.years_sems.find_one(
        {"_id": ObjectId(year_sem_id), "department_key": department_key}
    ):
        return jsonify({"msg": "Invalid semester/year"}), 400

    # check unique email
    if mongo.db.users.find_one({"email": email}):
        return jsonify({"msg": "Email already exists"}), 400

    user_id = generate_unique_id(full_name)
    hashed_pw = hash_password(password)

    student_doc = {
        "user_id": user_id,
        "full_name": full_name,
        "email": email,
        "password": hashed_pw,
        "role": "Student",
        "department_key": department_key,
        "year_sem_id": ObjectId(year_sem_id),
        "created_at": datetime.utcnow(),
        "is_active": True,
    }
    mongo.db.users.insert_one(student_doc)
    mongo.db.logs.insert_one(
        {
            "action": "Student Created",
            "user_id": user_id,
            "department_key": department_key,
            "by": admin_user_id,
            "timestamp": datetime.utcnow(),
        }
    )
    return (
        jsonify(
            {
                "status": "ok",
                "msg": "Student created",
                "student": {"user_id": user_id, "full_name": full_name, "email": email},
            }
        ),
        201,
    )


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
                        "type": "profile_update",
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
    reqs = list(
        mongo.db.update_requests.find(
            {"department_key": department_key, "status": "Pending"}, {"_id": 0}
        )
    .sort("requested_at", -1)
    )
    return jsonify({"count": len(reqs), "requests": reqs}), 200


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

    department_key = get_admin_department_key(admin_user_id)
    req = mongo.db.update_requests.find_one(
        {
            "request_id": request_id,
            "department_key": department_key,
            "status": "Pending",
        }
    )
    if not req:
        return jsonify({"msg": "Invalid request_id"}), 404

    changes = req.get("changes", {})
    target_user_id = req.get("requester_id")
    allowed_fields = {"full_name", "phone", "address"}
    changes = {
        key: value
        for key, value in changes.items()
        if key in allowed_fields and isinstance(value, str) and value.strip()
    }
    if req.get("type") != "profile_update" or not changes or not target_user_id:
        return jsonify({"msg": "Request contains no valid profile changes"}), 422

    user_update = mongo.db.users.update_one(
        {
            "user_id": target_user_id,
            "role": "Student",
            "department_key": department_key,
        },
        {"$set": {**changes, "updated_at": datetime.utcnow()}},
    )
    if user_update.matched_count == 0:
        return jsonify({"msg": "Requesting student was not found"}), 404

    mongo.db.update_requests.update_one(
        {"request_id": request_id, "status": "Pending"},
        {
            "$set": {
                "status": "Approved",
                "approved_by": admin_user_id,
                "approved_at": datetime.utcnow(),
            }
        },
    )
    mongo.db.logs.insert_one(
        {
            "action": "Request Approved",
            "request_id": request_id,
            "by": admin_user_id,
            "timestamp": datetime.utcnow(),
        }
    )
    return jsonify({"status": "ok", "msg": "Request approved"}), 200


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

    department_key = get_admin_department_key(admin_user_id)
    req = mongo.db.update_requests.find_one(
        {
            "request_id": request_id,
            "department_key": department_key,
            "status": "Pending",
        }
    )
    if not req:
        return jsonify({"msg": "Invalid request_id"}), 404

    mongo.db.update_requests.update_one(
        {"request_id": request_id, "status": "Pending"},
        {
            "$set": {
                "status": "Rejected",
                "rejected_by": admin_user_id,
                "rejected_at": datetime.utcnow(),
                "rejected_reason": reason,
            }
        },
    )
    mongo.db.logs.insert_one(
        {
            "action": "Request Rejected",
            "request_id": request_id,
            "by": admin_user_id,
            "reason": reason,
            "timestamp": datetime.utcnow(),
        }
    )
    return jsonify({"status": "ok", "msg": "Request rejected"}), 200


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

    if target_period_id:
        if not ObjectId.is_valid(target_period_id):
            return jsonify({"msg": "Invalid destination period"}), 422
        target_period = mongo.db.years_sems.find_one({
            "_id": ObjectId(target_period_id),
            "department_key": dept_key,
        })
        if not target_period:
            return jsonify({"msg": "Destination period is not in your department"}), 422

        result = mongo.db.users.update_many(
            {
                "user_id": {"$in": list(set(ids))},
                "role": "Student",
                "department_key": dept_key,
            },
            {"$set": {"year_sem_id": target_period["_id"], "updated_at": datetime.utcnow()}},
        )
        return jsonify({
            "status": "ok",
            "msg": f"Promoted {result.modified_count} students",
            "promoted_count": result.modified_count,
        }), 200

    modified_count = 0

    # Get department semesters sorted
    semesters = list(
        mongo.db.years_sems.find({"department_key": dept_key}, {"_id": 1, "name": 1})
    )

    semesters.sort(key=lambda x: x["name"])

    for student_id in ids:

        student = mongo.db.users.find_one(
            {"user_id": student_id, "role": "Student", "department_key": dept_key}
        )

        if not student:
            continue

        current_id = student.get("year_sem_id")

        # Find index
        current_index = next(
            (i for i, s in enumerate(semesters) if s["_id"] == current_id), None
        )

        if current_index is None:
            continue

        # If already last semester
        if current_index + 1 >= len(semesters):
            continue

        next_sem = semesters[current_index + 1]["_id"]

        mongo.db.users.update_one(
            {"user_id": student_id},
            {"$set": {"year_sem_id": next_sem, "updated_at": datetime.utcnow()}},
        )

        modified_count += 1

    return jsonify({"status": "ok", "msg": f"Promoted {modified_count} students"}), 200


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

    # gather summary data
    students = list(
        mongo.db.users.find(
            {"role": "Student", "department_key": department_key},
            {"_id": 0, "password": 0},
        )
    )
    teachers = list(
        mongo.db.users.find(
            {"role": "Teacher", "department_key": department_key},
            {"_id": 0, "password": 0},
        )
    )
    courses = list(
        mongo.db.courses.find({"department_key": department_key}, {"_id": 0})
    )
    years_sems = list(
        mongo.db.years_sems.find({"department_key": department_key}, {"_id": 0})
    )

    report_data = {
        "department_key": department_key,
        "generated_at": datetime.utcnow().isoformat(),
        "students_count": len(students),
        "teachers_count": len(teachers),
        "courses_count": len(courses),
        "years_sems": years_sems,
    }

    # Try PDF if reportlab available
    if REPORTLAB_AVAILABLE:
        buffer = io.BytesIO()
        p = canvas.Canvas(buffer, pagesize=letter)
        p.setFont("Helvetica", 12)
        p.drawString(30, 750, f"Department Report - {department_key}")
        p.drawString(30, 735, f"Generated: {report_data['generated_at']}")
        p.drawString(30, 710, f"Students: {report_data['students_count']}")
        p.drawString(30, 695, f"Teachers: {report_data['teachers_count']}")
        p.drawString(30, 680, f"Courses: {report_data['courses_count']}")
        y = 660
        p.drawString(30, y, "Years / Semesters:")
        for ys in years_sems:
            y -= 15
            p.drawString(
                40,
                y,
                f"- {ys.get('name')} ({ys.get('type')}) {ys.get('start_month','')} to {ys.get('end_month','')}",
            )
            if y < 80:
                p.showPage()
                y = 750
        p.showPage()
        p.save()
        buffer.seek(0)
        return send_file(
            buffer,
            as_attachment=True,
            download_name=f"{department_key}_report.pdf",
            mimetype="application/pdf",
        )

    # fallback: return JSON
    return jsonify({"msg": "PDF generation dependency is unavailable"}), 503


# -------------------------
# Admin <-> Teacher messaging (simpler)
# -------------------------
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

    department_key = get_admin_department_key(admin_user_id)
    recipient = mongo.db.users.find_one(
        {
            "user_id": to_user_id,
            "role": {"$in": ["Teacher", "Student"]},
            "department_key": department_key,
        },
        {"_id": 0, "user_id": 1},
    )
    if not department_key or not recipient:
        return jsonify({"msg": "Recipient is not in your department"}), 404

    # store a simple message document
    msg = {
        "from_user_id": admin_user_id,
        "to_user_id": to_user_id,
        "subject": subject,
        "body": body,
        "status": "unread",
        "sent_at": datetime.utcnow(),
    }
    mongo.db.messages.insert_one(msg)
    mongo.db.logs.insert_one(
        {
            "action": "Message Sent",
            "from": admin_user_id,
            "to": to_user_id,
            "subject": subject,
            "timestamp": datetime.utcnow(),
        }
    )
    return jsonify({"status": "ok", "msg": "Message sent"}), 201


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
    messages = list(
        mongo.db.messages.find(
            {"$or": [
                {"to_user_id": admin_user_id},
                {"from_user_id": admin_user_id},
            ]},
            {"_id": 0},
        )
        .sort("sent_at", -1)
        .limit(50)
    )
    other_user_ids = {
        message.get("from_user_id") if message.get("to_user_id") == admin_user_id
        else message.get("to_user_id")
        for message in messages
    }
    users = {
        user["user_id"]: user.get("full_name") or user.get("email") or user["user_id"]
        for user in mongo.db.users.find(
            {"user_id": {"$in": list(other_user_ids)}},
            {"_id": 0, "user_id": 1, "full_name": 1, "email": 1},
        )
    }
    for message in messages:
        is_sent = message.get("from_user_id") == admin_user_id
        other_id = message.get("to_user_id") if is_sent else message.get("from_user_id")
        message["direction"] = "sent" if is_sent else "received"
        message["contact_name"] = users.get(other_id, other_id or "Unknown")
    return jsonify({"count": len(messages), "messages": messages}), 200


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

    students = list(
        mongo.db.users.find(
            {"role": "Student", "department_key": dept_key},
            {
                "_id": 0,
                "user_id": 1,
                "full_name": 1,
                "email": 1,
                "year_sem_id": 1,  # 🔥 CHANGE HERE
                "is_active": 1,
                "created_at": 1,
                "department_key": 1,
            },
        )
    )

    # Get department years/sems
    years_sems = list(
        mongo.db.years_sems.find(
            {"department_key": dept_key}, {"_id": 1, "name": 1, "type": 1}
        )
    )

    # Convert ObjectId to string
    for ys in years_sems:
        ys["_id"] = str(ys["_id"])

    # Attach department name
    dept = mongo.db.departments.find_one(
        {"department_key": dept_key}, {"_id": 0, "name": 1}
    )

    dept_name = dept.get("name") if dept else "Unknown"

    for s in students:

        if s.get("created_at"):
            s["created_at"] = s["created_at"].isoformat()

        if s.get("year_sem_id"):
            s["year_sem_id"] = str(s["year_sem_id"])

        s["department_name"] = dept_name

    return (
        jsonify({"status": "ok", "students": students, "years_sems": years_sems}),
        200,
    )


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

    student = mongo.db.users.find_one(
        {"user_id": user_id, "role": "Student", "department_key": dept_key}
    )

    if not student:
        return jsonify({"msg": "Student not found"}), 404

    new_status = not student.get("is_active", True)

    mongo.db.users.update_one({"user_id": user_id}, {"$set": {"is_active": new_status}})

    return jsonify({"status": "ok", "is_active": new_status}), 200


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

    student = mongo.db.users.find_one(
        {"user_id": student_id, "role": "Student", "department_key": dept_key}
    )

    if not student:
        return jsonify({"msg": "Student not found"}), 404

    update_fields = {}

    if full_name:
        update_fields["full_name"] = full_name

    if email:
        update_fields["email"] = email

    if year_sem_id:
        update_fields["year_sem_id"] = ObjectId(year_sem_id)

    mongo.db.users.update_one({"user_id": student_id}, {"$set": update_fields})

    return jsonify({"status": "ok", "msg": "Student updated successfully"}), 200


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

    result = mongo.db.users.delete_one(
        {"user_id": student_id, "role": "Student", "department_key": dept_key}
    )

    if result.deleted_count == 0:
        return jsonify({"msg": "Student not found"}), 404

    return jsonify({"status": "ok", "msg": "Student deleted successfully"}), 200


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

    student = mongo.db.users.find_one(
        {"user_id": student_id, "role": "Student", "department_key": dept_key}
    )

    if not student:
        return jsonify({"msg": "Student not found"}), 404

    hashed = hash_password(password)

    mongo.db.users.update_one({"user_id": student_id}, {"$set": {"password": hashed}})

    return jsonify({"status": "ok", "msg": "Password updated"}), 200


# -------------------------
# Create Teacher (Admin)
# -------------------------
@admin_bp.route("/create-teacher", methods=["POST"])
@jwt_required()
@role_required("Admin")
def create_teacher():

    jwt_sub = get_jwt_identity()
    admin_user_id = jwt_sub if isinstance(jwt_sub, str) else jwt_sub.get("user_id")

    data = request.get_json() or {}

    full_name = data.get("full_name")
    email = data.get("email")
    password = data.get("password", "changeme123")
    try:
        max_load = int(data.get("max_load", 6))
    except (TypeError, ValueError):
        return jsonify({"msg": "max_load must be an integer"}), 422

    department_key = get_admin_department_key(admin_user_id)

    if not (full_name and email and department_key):
        return jsonify({"msg": "full_name, email and department_key required"}), 422
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from sqlalchemy.exc import IntegrityError
        from extensions import db
        from models.relational import AuditEvent, User

        admin, department = _relational_admin_context()
        if not admin or not department or department.code != department_key:
            return jsonify({"msg": "No department assigned to this admin"}), 403
        if (
            not isinstance(full_name, str)
            or not isinstance(email, str)
            or not isinstance(password, str)
            or not full_name.strip()
            or not email.strip()
            or len(password) < 8
            or max_load < 1
        ):
            return jsonify(
                {"msg": "Valid name, email, password, and max_load are required"}
            ), 422
        email = email.strip().lower()
        if User.query.filter_by(
            organization_id=admin.organization_id,
            email=email,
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
            password_hash=hash_password(password),
            role="Teacher",
            is_active=True,
            profile={"max_load": max_load},
        )
        try:
            db.session.add(teacher)
            db.session.flush()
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
        return jsonify(
            {
                "status": "ok",
                "msg": "Teacher created",
                "teacher": {
                    "teacher_id": teacher.public_id,
                    "full_name": teacher.full_name,
                    "email": teacher.email,
                },
            }
        ), 201

    if mongo.db.users.find_one({"email": email}):
        return jsonify({"msg": "Email already exists"}), 400

    teacher_id = generate_unique_id(full_name)

    teacher_doc = {
        "user_id": teacher_id,
        "full_name": full_name,
        "email": email,
        "password": hash_password(password),
        "role": "Teacher",
        "department_key": department_key,
        "created_at": datetime.utcnow(),
        "is_active": True,
        "max_load": max_load,
    }

    mongo.db.users.insert_one(teacher_doc)

    return (
        jsonify(
            {
                "status": "ok",
                "msg": "Teacher created",
                "teacher": {
                    "teacher_id": teacher_id,
                    "full_name": full_name,
                    "email": email,
                },
            }
        ),
        201,
    )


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

    teachers = list(
        mongo.db.users.find(
            {"role": "Teacher", "department_key": dept_key},
            {
                "_id": 0,
                "user_id": 1,
                "full_name": 1,
                "email": 1,
                "created_at": 1,
                "is_active": 1,
                "max_load": 1,
            },
        )
    )

    # department name
    dept = mongo.db.departments.find_one(
        {"department_key": dept_key}, {"_id": 0, "name": 1}
    )

    dept_name = dept.get("name") if dept else "Unknown"

    for t in teachers:
        t["department_name"] = dept_name

        assignments = list(
            mongo.db.teacher_assignments.find({"teacher_id": t["user_id"]})
        )

        valid_courses = set()

        for a in assignments:
            course = mongo.db.courses.find_one({"course_id": a["course_id"]})
            if course:
                valid_courses.add(a["course_id"])

        t["courses_assigned"] = len(valid_courses)

        if t.get("created_at"):
            t["created_at"] = t["created_at"].isoformat()

        t["max_load"] = t.get("max_load", 6)

    return jsonify({"status": "ok", "teachers": teachers}), 200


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

    teacher = mongo.db.users.find_one({"user_id": teacher_id, "role": "Teacher"})

    if not teacher:
        return jsonify({"msg": "Teacher not found"}), 404

    new_status = not teacher.get("is_active", True)

    mongo.db.users.update_one(
        {"user_id": teacher_id}, {"$set": {"is_active": new_status}}
    )

    return jsonify({"status": "ok", "is_active": new_status}), 200


# -------------------------
# Teacher Details
# -------------------------
@admin_bp.route("/teacher/<teacher_id>", methods=["GET"])
@jwt_required()
@role_required("Admin")
def teacher_details(teacher_id):

    teacher = mongo.db.users.find_one(
        {"user_id": teacher_id, "role": "Teacher"}, {"_id": 0, "password": 0}
    )

    if not teacher:
        return jsonify({"msg": "Teacher not found"}), 404

    assignments = list(
        mongo.db.teacher_assignments.find({"teacher_id": teacher_id}, {"_id": 0})
    )

    # 🔥 GET DEPARTMENT NAME
    dept = mongo.db.departments.find_one(
        {"department_key": teacher.get("department_key")}, {"_id": 0, "name": 1}
    )
    teacher["department_name"] = dept.get("name") if dept else "—"

    courses = []
    seen = set()  # 🔥 prevent duplicates

    for a in assignments:

        course_id = a.get("course_id")

        if not course_id or course_id in seen:
            continue  # skip invalid / duplicate

        course = mongo.db.courses.find_one({"course_id": course_id}, {"_id": 0})

        if course:
            courses.append(course)
            seen.add(course_id)

    return (
        jsonify(
            {
                "teacher": teacher,
                "courses": courses,
                "teaching_load": {
                    "courses": len(courses),
                    "max": teacher.get("max_load", 6),
                },
            }
        ),
        200,
    )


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

    # ✅ ONLY THIS DEPARTMENT
    total = mongo.db.users.count_documents(
        {"role": "Teacher", "department_key": dept_key}
    )

    assignments = list(
        mongo.db.teacher_assignments.find(
            {"department_key": dept_key}, {"_id": 0, "teacher_id": 1, "course_id": 1}
        )
    )

    valid_teacher_ids = set()

    for a in assignments:
        course = mongo.db.courses.find_one(
            {"course_id": a["course_id"], "department_key": dept_key}
        )
        if course:
            valid_teacher_ids.add(a["teacher_id"])

    assigned = len(valid_teacher_ids)
    unassigned = max(total - assigned, 0)

    return (
        jsonify(
            {
                "total_teachers": total,
                "assigned_teachers": assigned,
                "unassigned_teachers": unassigned,
            }
        ),
        200,
    )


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
    print("ADMIN DEPT:", dept_key)

    courses = list(
        mongo.db.courses.find(
            {"department_key": dept_key},
            {
                "_id": 0,
                "course_id": 1,
                "name": 1,
                "code": 1,
                "year_sem_name": 1,
                "created_at": 1,
            },
        )
    )

    # 🔥 Add teacher count per course (very useful for UI)
    for c in courses:

        teacher_count = mongo.db.teacher_assignments.count_documents(
            {"course_id": c["course_id"]}
        )

        c["teachers_assigned"] = teacher_count

        if c.get("created_at"):
            c["created_at"] = c["created_at"].isoformat()

    return jsonify({"status": "ok", "courses": courses}), 200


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

    teacher = mongo.db.users.find_one({
        "user_id": teacher_id,
        "role": "Teacher",
        "department_key": dept_key
    })

    if not teacher:
        return jsonify({"msg": "Teacher not found"}), 404

    update_fields = {}

    if full_name:
        update_fields["full_name"] = full_name

    if email:
        update_fields["email"] = email

    if max_load is not None:
        update_fields["max_load"] = int(max_load)

    mongo.db.users.update_one(
        {"user_id": teacher_id},
        {"$set": update_fields}
    )

    return jsonify({
        "status": "ok",
        "msg": "Teacher updated successfully"
    }), 200
    
    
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

    teacher = mongo.db.users.find_one({
        "user_id": teacher_id,
        "role": "Teacher",
        "department_key": dept_key
    })

    if not teacher:
        return jsonify({"msg": "Teacher not found"}), 404

    hashed = hash_password(password)

    mongo.db.users.update_one(
        {"user_id": teacher_id},
        {"$set": {"password": hashed}}
    )

    return jsonify({"status": "ok", "msg": "Password updated"}), 200