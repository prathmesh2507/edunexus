from flask import Blueprint, current_app, g, jsonify, request, send_file
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime, timedelta
from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import inch
from extensions import db, limiter
from middleware.auth_middleware import role_required
from models.attendance_model import (
    validate_attendance_data, validate_bulk_attendance,
    get_attendance_summary, generate_attendance_report_data
)
from models.marks_model import (
    validate_marks_data, validate_bulk_marks, calculate_percentage,
    calculate_grade, get_marks_summary, get_student_performance_analysis
)
from utils.file_handler import (
    validate_file_upload, create_file_record, get_safe_file_path,
    sanitize_filename, organize_by_date
)
from utils.validators import sanitize_input, validate_choice
from utils.helper import success_response, error_response, paginate_results
import os
import random
from uuid import uuid4
from urllib.parse import urlsplit
from decimal import Decimal, InvalidOperation
from uuid import UUID

teacher_bp = Blueprint("teacher_bp", __name__)

def _postgres_enabled():
    return current_app.config.get("DATABASE_BACKEND") == "postgres"


def _relational_user(identifier, role=None):
    from models.relational import User

    organization_id = getattr(g, "organization_id", None)
    if not organization_id or not identifier:
        return None
    query = User.query.filter_by(organization_id=organization_id)
    try:
        user = query.filter_by(id=UUID(str(identifier))).first()
    except ValueError:
        user = None
    if user is None:
        user = query.filter_by(public_id=str(identifier)).first()
    if role and user and user.role != role:
        return None
    return user


def _relational_user_query(organization_id, role=None):
    from models.relational import User

    query = User.query.filter_by(organization_id=organization_id)
    if role:
        query = query.filter_by(role=role)
    return query


def _relational_course(identifier):
    from models.relational import Course

    organization_id = getattr(g, "organization_id", None)
    if not organization_id or not identifier:
        return None
    query = Course.query.filter_by(organization_id=organization_id)
    try:
        course = query.filter_by(id=UUID(str(identifier))).first()
    except ValueError:
        course = None
    return course or query.filter_by(code=str(identifier)).first()


def _relational_course_query(organization_id):
    from models.relational import Course

    return Course.query.filter_by(organization_id=organization_id)


def _relational_student_payload(student):
    profile = student.profile or {}
    student_id = student.public_id or str(student.id)
    return {
        "user_id": student_id,
        "student_id": student_id,
        "full_name": student.full_name,
        "email": student.email,
        "roll_number": profile.get("roll_number"),
        "year_sem_id": (
            str(profile["academic_period_id"])
            if profile.get("academic_period_id")
            else None
        ),
    }


def _relational_teacher_assignment(teacher, course):
    from models.relational import TeacherAssignment

    return TeacherAssignment.query.filter_by(
        organization_id=teacher.organization_id,
        teacher_id=teacher.id,
        course_id=course.id,
    ).first() is not None


def _relational_student_enrolled(student, course):
    from models.relational import Enrollment

    return Enrollment.query.filter_by(
        organization_id=student.organization_id,
        student_id=student.id,
        course_id=course.id,
        status="active",
    ).first() is not None


def _relational_teacher_records():
    teacher = _relational_user(getattr(g, "user_id", None), "Teacher")
    if not teacher:
        return None, None
    return teacher, getattr(g, "organization_id", None)


# File upload configuration
UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER") or os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "uploads",
)


def _resource_upload_folder():
    root = UPLOAD_FOLDER
    if root == os.environ.get("UPLOAD_FOLDER"):
        root = current_app.config.get("UPLOAD_FOLDER") or root
    return os.path.join(root, "resources")

# --------------------------
# Helper Functions
# --------------------------

def is_teacher_assigned(teacher_id, course_id):
    """Check if teacher is assigned to a particular course"""
    if _postgres_enabled():
        teacher = _relational_user(teacher_id, "Teacher")
        course = _relational_course(course_id)
        return bool(
            teacher
            and course
            and course.organization_id == teacher.organization_id
            and _relational_teacher_assignment(teacher, course)
        )
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


def get_teacher_courses(teacher_id):
    """Get all course IDs assigned to the teacher"""
    if _postgres_enabled():
        from models.relational import Course, TeacherAssignment

        teacher = _relational_user(teacher_id, "Teacher")
        if not teacher:
            return []
        assignments = TeacherAssignment.query.filter_by(
            organization_id=teacher.organization_id,
            teacher_id=teacher.id,
        ).all()
        course_ids = [assignment.course_id for assignment in assignments]
        if not course_ids:
            return []
        return [
            course.code
            for course in Course.query.filter(
                Course.organization_id == teacher.organization_id,
                Course.id.in_(course_ids),
            ).all()
        ]
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


def _teacher_course_students(course_id):
    if _postgres_enabled():
        from models.relational import Enrollment, User

        course = _relational_course(course_id)
        if not course:
            return []
        enrollments = (
            Enrollment.query.join(User, Enrollment.student_id == User.id)
            .filter(
                Enrollment.organization_id == course.organization_id,
                Enrollment.course_id == course.id,
                Enrollment.status == "active",
                User.role == "Student",
            )
            .all()
        )
        return [
            {
                **_relational_student_payload(student),
                "enrolled_courses": [course.code],
            }
            for enrollment in enrollments
            if (student := db.session.get(User, enrollment.student_id))
        ]
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


def _is_student_enrolled_in_course(student_id, course_id):
    if _postgres_enabled():
        course = _relational_course(course_id)
        student = _relational_user(student_id, "Student")
        return bool(
            course
            and student
            and course.organization_id == student.organization_id
            and _relational_student_enrolled(student, course)
        )
    return any(
        student.get("user_id") == student_id
        for student in _teacher_course_students(course_id)
    )


# --------------------------
# 1️⃣ Dashboard Overview
# --------------------------
@teacher_bp.route("/dashboard", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def teacher_dashboard():
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
    if _postgres_enabled():
        from datetime import date
        from models.relational import (
            Assessment,
            AttendanceRecord,
            Course,
            Enrollment,
            Mark,
            TeacherAssignment,
        )

        teacher, organization_id = _relational_teacher_records()
        if not teacher:
            return jsonify({"error": "Teacher not found"}), 404
        course_ids = [
            assignment.course_id
            for assignment in TeacherAssignment.query.filter_by(
                organization_id=organization_id,
                teacher_id=teacher.id,
            ).all()
        ]
        courses = (
            Course.query.filter(
                Course.organization_id == organization_id,
                Course.id.in_(course_ids),
            )
            .order_by(Course.name)
            .all()
            if course_ids
            else []
        )
        enrollments = (
            Enrollment.query.filter(
                Enrollment.organization_id == organization_id,
                Enrollment.course_id.in_(course_ids),
                Enrollment.status == "active",
            ).all()
            if course_ids
            else []
        )
        attendance = AttendanceRecord.query.filter_by(
            organization_id=organization_id,
            teacher_id=teacher.id,
        ).all()
        attendance_by_week = {}
        start_date = date.today() - timedelta(days=27)
        today = date.today()
        present_count = 0
        classes_today = set()
        for record in attendance:
            if record.status == "present":
                present_count += 1
            if record.attended_on == today:
                classes_today.add(
                    (record.course_id, record.attended_on, record.period)
                )
            offset = (record.attended_on - start_date).days
            if 0 <= offset < 28:
                bucket = offset // 7
                totals = attendance_by_week.setdefault(
                    bucket, {"present": 0, "total": 0}
                )
                totals["total"] += 1
                if record.status == "present":
                    totals["present"] += 1
        assessments = (
            Assessment.query.filter(
                Assessment.organization_id == organization_id,
                Assessment.course_id.in_(course_ids),
            ).all()
            if course_ids
            else []
        )
        assessments_by_id = {assessment.id: assessment for assessment in assessments}
        marks = (
            Mark.query.join(Assessment, Mark.assessment_id == Assessment.id)
            .filter(
                Mark.organization_id == organization_id,
                Assessment.course_id.in_(course_ids),
            )
            .all()
            if course_ids
            else []
        )
        marks_ranges = {"0-40": 0, "41-60": 0, "61-80": 0, "81-100": 0}
        for mark in marks:
            assessment = assessments_by_id.get(mark.assessment_id)
            if not assessment or not assessment.total_marks:
                continue
            percentage = float(mark.marks_obtained / assessment.total_marks * 100)
            bucket = (
                "0-40"
                if percentage <= 40
                else "41-60"
                if percentage <= 60
                else "61-80"
                if percentage <= 80
                else "81-100"
            )
            marks_ranges[bucket] += 1
        course_names = {course.id: course.name for course in courses}
        recent_records = [
            {
                "activity": "Attendance recorded",
                "course_name": course_names.get(record.course_id, ""),
                "date": record.attended_on.isoformat(),
                "status": record.status.title(),
                "timestamp": record.created_at,
            }
            for record in sorted(
                attendance,
                key=lambda row: row.created_at or datetime.min,
                reverse=True,
            )[:10]
        ]
        recent_records.extend(
            {
                "activity": "Marks recorded",
                "course_name": course_names.get(
                    assessments_by_id[mark.assessment_id].course_id, ""
                ),
                "date": mark.created_at.date().isoformat(),
                "status": "completed",
                "timestamp": mark.created_at,
            }
            for mark in sorted(
                marks,
                key=lambda row: row.created_at,
                reverse=True,
            )[:10]
        )
        recent_records.sort(
            key=lambda row: str(row.get("timestamp") or ""),
            reverse=True,
        )
        serialized_courses = [
            {
                "course_id": course.code,
                "course_name": course.name,
                "course_code": course.code,
                "name": course.name,
                "code": course.code,
                "student_count": sum(
                    enrollment.course_id == course.id for enrollment in enrollments
                ),
            }
            for course in courses
        ]
        return jsonify(
            {
                "status": "ok",
                "dashboard": {
                    "teacher_id": teacher.public_id or str(teacher.id),
                    "total_courses": len(courses),
                    "total_students": len(
                        {enrollment.student_id for enrollment in enrollments}
                    ),
                    # The relational schema has no teacher-owned request entity yet.
                    "pending_requests": 0,
                    "classes_today": len(classes_today),
                    "attendance_rate": round(
                        present_count / len(attendance) * 100,
                        2,
                    )
                    if attendance
                    else 0,
                    "attendance_trend": {
                        "labels": [
                            (start_date + timedelta(days=index * 7)).strftime("%b %d")
                            for index in range(4)
                        ],
                        "values": [
                            round(
                                attendance_by_week[index]["present"]
                                / attendance_by_week[index]["total"]
                                * 100,
                                2,
                            )
                            if attendance_by_week.get(index, {}).get("total")
                            else 0
                            for index in range(4)
                        ],
                    },
                    "marks_distribution": {
                        "labels": list(marks_ranges),
                        "values": list(marks_ranges.values()),
                    },
                    "courses": serialized_courses,
                    "recent_logs": recent_records[:10],
                },
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# --------------------------
# 2️⃣ Mark Attendance
# --------------------------
@teacher_bp.route("/attendance/mark", methods=["POST"])
@jwt_required()
@role_required("Teacher")
def mark_attendance():
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
    data = request.get_json() or {}

    required = ["course_id", "student_id", "date", "period", "status"]
    if not all(k in data for k in required):
        return jsonify({"error": "Missing required fields"}), 400
    if _postgres_enabled():
        from datetime import date
        from sqlalchemy.exc import IntegrityError
        from extensions import db
        from models.relational import AttendanceRecord

        teacher, organization_id = _relational_teacher_records()
        course = _relational_course(data["course_id"])
        student = _relational_user(data["student_id"], "Student")
        if not teacher or not course or course.organization_id != organization_id:
            return jsonify({"error": "Course not found"}), 404
        if not _relational_teacher_assignment(teacher, course):
            return jsonify({"error": "Unauthorized: You are not assigned to this course"}), 403
        if not student or not _relational_student_enrolled(student, course):
            return jsonify({"error": "Student is not enrolled in this course"}), 403
        valid, validation_error = validate_attendance_data(
            {**data, "status": str(data["status"]).title()}
        )
        if not valid:
            return jsonify({"error": validation_error}), 400
        attended_on = date.fromisoformat(data["date"])
        period = str(int(data["period"]))
        duplicate = AttendanceRecord.query.filter_by(
            organization_id=organization_id,
            student_id=student.id,
            course_id=course.id,
            attended_on=attended_on,
            period=period,
        ).first()
        if duplicate:
            return jsonify({"error": "Attendance has already been recorded"}), 409
        record = AttendanceRecord(
            organization_id=organization_id,
            student_id=student.id,
            course_id=course.id,
            teacher_id=teacher.id,
            attended_on=attended_on,
            period=period,
            status=str(data["status"]).lower(),
            notes=data.get("remark", ""),
        )
        try:
            db.session.add(record)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"error": "Attendance has already been recorded"}), 409
        except (InvalidOperation, TypeError, ValueError):
            db.session.rollback()
            current_app.logger.exception("PostgreSQL attendance creation failed")
            return jsonify({"error": "Attendance could not be recorded"}), 500
        return jsonify({"status": "ok", "message": "Attendance marked successfully"}), 201
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# --------------------------
# 3️⃣ Update Attendance
# --------------------------
@teacher_bp.route("/attendance/update", methods=["PUT"])
@jwt_required()
@role_required("Teacher")
def update_attendance():
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
    data = request.get_json() or {}

    if not data.get("attendance_id") or not data.get("status"):
        return jsonify({"error": "attendance_id and status required"}), 400
    if _postgres_enabled():
        from uuid import UUID
        from extensions import db
        from models.relational import AttendanceRecord

        try:
            attendance_id = UUID(str(data["attendance_id"]))
        except ValueError:
            return jsonify({"error": "Invalid attendance_id"}), 400
        teacher, organization_id = _relational_teacher_records()
        record = AttendanceRecord.query.filter_by(
            id=attendance_id,
            organization_id=organization_id,
            teacher_id=getattr(g, "user_id", None),
        ).first()
        if not teacher or not record:
            return jsonify({"error": "Record not found or unauthorized"}), 404
        valid, validation_error = validate_attendance_data(
            {
                "course_id": str(record.course_id),
                "student_id": str(record.student_id),
                "date": record.attended_on.isoformat(),
                "period": record.period,
                "status": str(data["status"]).title(),
            }
        )
        if not valid:
            return jsonify({"error": validation_error}), 400
        record.status = str(data["status"]).lower()
        if "remark" in data:
            record.notes = data["remark"]
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL attendance update failed")
            return jsonify({"error": "Attendance could not be updated"}), 500
        return jsonify({"status": "ok", "message": "Attendance updated"}), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# --------------------------
# 4️⃣ View Attendance
# --------------------------
@teacher_bp.route("/attendance/view", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def view_attendance():
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
    course_id = request.args.get("course_id")

    if _postgres_enabled():
        from datetime import date
        from extensions import db
        from models.relational import AttendanceRecord

        teacher, organization_id = _relational_teacher_records()
        if not teacher:
            return jsonify({"error": "Teacher not found"}), 404
        query = AttendanceRecord.query.filter_by(
            organization_id=organization_id,
            teacher_id=teacher.id,
        )
        if course_id:
            course = _relational_course(course_id)
            if not course:
                return jsonify({"error": "Course not found"}), 404
            if not _relational_teacher_assignment(teacher, course):
                return jsonify({"error": "Unauthorized: Not assigned to this course"}), 403
            query = query.filter_by(course_id=course.id)
        if request.args.get("date"):
            try:
                query = query.filter_by(
                    attended_on=date.fromisoformat(request.args["date"])
                )
            except ValueError:
                return jsonify({"error": "Date must be in YYYY-MM-DD format"}), 400
        records = query.order_by(AttendanceRecord.attended_on.desc()).all()
        students = {
            user.id: user
            for user in _relational_user_query(organization_id, "Student").all()
        }
        courses = {
            course.id: course
            for course in _relational_course_query(organization_id).all()
        }
        return jsonify(
            {
                "status": "ok",
                "records": [
                    {
                        "attendance_id": str(record.id),
                        "teacher_id": teacher.public_id or str(teacher.id),
                        "course_id": courses[record.course_id].code,
                        "student_id": students[record.student_id].public_id
                        or str(record.student_id),
                        "date": record.attended_on.isoformat(),
                        "period": int(record.period),
                        "status": record.status.title(),
                        "remark": record.notes or "",
                        "timestamp": record.created_at,
                    }
                    for record in records
                ],
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# --------------------------
# 5️⃣ Add Marks
# --------------------------
@teacher_bp.route("/marks/add", methods=["POST"])
@jwt_required()
@role_required("Teacher")
def add_marks():
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
    data = request.get_json() or {}

    required = ["course_id", "student_id", "assessment", "marks_obtained", "total_marks"]
    if not all(k in data for k in required):
        return jsonify({"error": "Missing fields"}), 400
    if _postgres_enabled():
        from sqlalchemy.exc import IntegrityError
        from extensions import db
        from models.relational import Assessment, Mark

        teacher, organization_id = _relational_teacher_records()
        course = _relational_course(data["course_id"])
        student = _relational_user(data["student_id"], "Student")
        if not teacher or not course or course.organization_id != organization_id:
            return jsonify({"error": "Course not found"}), 404
        if not _relational_teacher_assignment(teacher, course):
            return jsonify({"error": "Unauthorized: You are not assigned to this course"}), 403
        if not student or not _relational_student_enrolled(student, course):
            return jsonify({"error": "Student is not enrolled in this course"}), 403
        valid, validation_error = validate_marks_data(data)
        if not valid:
            return jsonify({"error": validation_error}), 400
        assessment_name = str(data["assessment"]).strip()
        try:
            total_marks = Decimal(str(data["total_marks"]))
            marks_obtained = Decimal(str(data["marks_obtained"]))
        except (ArithmeticError, TypeError, ValueError):
            return jsonify({"error": "Marks must be numeric values"}), 400
        if not total_marks.is_finite() or not marks_obtained.is_finite():
            return jsonify({"error": "Marks must be finite numeric values"}), 400
        assessment = Assessment.query.filter_by(
            organization_id=organization_id,
            course_id=course.id,
            name=assessment_name,
        ).first()
        if assessment and Decimal(assessment.total_marks) != total_marks:
            return jsonify(
                {"error": "Total marks do not match the existing course assessment"}
            ), 409
        if not assessment:
            assessment = Assessment(
                organization_id=organization_id,
                course_id=course.id,
                created_by_id=teacher.id,
                name=assessment_name,
                assessment_type=assessment_name.lower(),
                total_marks=total_marks,
            )
            db.session.add(assessment)
            db.session.flush()
        duplicate = Mark.query.filter_by(
            organization_id=organization_id,
            assessment_id=assessment.id,
            student_id=student.id,
        ).first()
        if duplicate:
            db.session.rollback()
            return jsonify({"error": "Marks already exist for this assessment"}), 409
        db.session.add(
            Mark(
                organization_id=organization_id,
                assessment_id=assessment.id,
                student_id=student.id,
                marks_obtained=marks_obtained,
                feedback=data.get("remarks", ""),
            )
        )
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"error": "Marks already exist for this assessment"}), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL marks creation failed")
            return jsonify({"error": "Marks could not be saved"}), 500
        return jsonify({"status": "ok", "message": "Marks added successfully"}), 201
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# --------------------------
# 6️⃣ Update Marks
# --------------------------
@teacher_bp.route("/marks/update", methods=["PUT"])
@jwt_required()
@role_required("Teacher")
def update_marks():
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
    data = request.get_json(silent=True) or {}

    if not data.get("marks_id"):
        return jsonify({"error": "marks_id required"}), 400
    if _postgres_enabled():
        from uuid import UUID
        from extensions import db
        from models.relational import Assessment, Course, Mark

        try:
            marks_id = UUID(str(data["marks_id"]))
        except ValueError:
            return jsonify({"error": "Invalid marks_id"}), 400
        teacher, organization_id = _relational_teacher_records()
        mark = (
            Mark.query.join(Assessment, Mark.assessment_id == Assessment.id)
            .filter(
                Mark.id == marks_id,
                Mark.organization_id == organization_id,
                Assessment.organization_id == organization_id,
            )
            .first()
        )
        if not teacher or not mark:
            return jsonify({"error": "Record not found or unauthorized"}), 404
        assessment = db.session.get(Assessment, mark.assessment_id)
        course = db.session.get(Course, assessment.course_id)
        if not course or not _relational_teacher_assignment(teacher, course):
            return jsonify({"error": "Record not found or unauthorized"}), 404
        has_marks = "marks_obtained" in data
        has_total = "total_marks" in data
        if has_marks != has_total:
            return jsonify(
                {"error": "marks_obtained and total_marks must be provided together"}
            ), 422
        if has_marks:
            try:
                obtained = Decimal(str(data["marks_obtained"]))
                total = Decimal(str(data["total_marks"]))
            except (ArithmeticError, TypeError, ValueError):
                return jsonify({"error": "Marks must be numeric values"}), 400
            if not obtained.is_finite() or not total.is_finite():
                return jsonify({"error": "Marks must be finite numeric values"}), 400
            if obtained < 0 or total <= 0 or obtained > total:
                return jsonify({"error": "Marks are outside the allowed range"}), 400
            if total != Decimal(assessment.total_marks):
                other_marks = Mark.query.filter(
                    Mark.assessment_id == assessment.id,
                    Mark.id != mark.id,
                    Mark.marks_obtained > total,
                ).first()
                if other_marks:
                    return jsonify(
                        {"error": "New total marks are below existing student marks"}
                    ), 409
                assessment.total_marks = total
            mark.marks_obtained = obtained
        if "remarks" in data:
            mark.feedback = data["remarks"]
        if not has_marks and "remarks" not in data:
            return jsonify({"error": "No valid fields to update"}), 400
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL marks update failed")
            return jsonify({"error": "Marks could not be updated"}), 500
        return jsonify(
            {"status": "ok", "message": "Marks updated successfully"}
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# --------------------------
# 7️⃣ Export Attendance Report (PDF)
# --------------------------
@teacher_bp.route("/attendance/export", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def export_attendance_report():
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
    course_id = request.args.get("course_id")

    if not course_id:
        return jsonify({"error": "course_id required"}), 400
    if not is_teacher_assigned(teacher_id, course_id):
        return jsonify({"error": "Unauthorized: Not assigned to this course"}), 403
    if _postgres_enabled():
        from collections import defaultdict
        from models.relational import AttendanceRecord, User

        teacher, organization_id = _relational_teacher_records()
        course = _relational_course(course_id)
        if not teacher or not course or not _relational_teacher_assignment(teacher, course):
            return jsonify({"error": "Unauthorized: Not assigned to this course"}), 403
        records = AttendanceRecord.query.filter_by(
            organization_id=organization_id,
            teacher_id=teacher.id,
            course_id=course.id,
        ).all()
        totals = defaultdict(lambda: {"present": 0, "total": 0})
        for record in records:
            totals[record.student_id]["total"] += 1
            if record.status == "present":
                totals[record.student_id]["present"] += 1
        students = {
            user.id: user
            for user in _relational_user_query(organization_id, "Student").all()
        }
        buffer = BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=A4)
        width, height = A4
        y = height - inch
        pdf.setFont("Helvetica-Bold", 14)
        pdf.drawString(inch, y, f"Attendance Report - {course.code}")
        y -= 0.4 * inch
        pdf.setFont("Helvetica", 11)
        pdf.drawString(inch, y, "Student ID")
        pdf.drawString(3.5 * inch, y, "Present / Total")
        pdf.drawString(5.5 * inch, y, "Percentage")
        y -= 0.3 * inch
        for student_id, counts in sorted(
            totals.items(),
            key=lambda row: (
                students[row[0]].full_name.lower()
                if row[0] in students
                else str(row[0])
            ),
        ):
            student = students.get(student_id)
            label = (
                student.public_id or str(student.id)
                if student
                else str(student_id)
            )
            percentage = round(counts["present"] / counts["total"] * 100, 2)
            pdf.drawString(inch, y, label[:35])
            pdf.drawString(3.5 * inch, y, f"{counts['present']} / {counts['total']}")
            pdf.drawString(5.5 * inch, y, f"{percentage}%")
            y -= 0.25 * inch
            if y < inch:
                pdf.showPage()
                y = height - inch
                pdf.setFont("Helvetica", 11)
        pdf.save()
        buffer.seek(0)
        return send_file(
            buffer,
            as_attachment=True,
            download_name=f"attendance_{sanitize_filename(course.code)}.pdf",
            mimetype="application/pdf",
        )
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# --------------------------
# 8️⃣ Analytics Overview
# --------------------------
@teacher_bp.route("/analytics/overview", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def analytics_overview():
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")

    courses = get_teacher_courses(teacher_id)
    if not courses:
        return jsonify({"error": "No assigned courses"}), 404
    if _postgres_enabled():
        from collections import defaultdict
        from models.relational import (
            Assessment,
            AttendanceRecord,
            Mark,
        )

        teacher, organization_id = _relational_teacher_records()
        if not teacher:
            return jsonify({"error": "Teacher not found"}), 404
        relational_courses = [
            course
            for course in _relational_course_query(organization_id).all()
            if course.code in courses
        ]
        course_by_id = {course.id: course for course in relational_courses}
        attendance_totals = defaultdict(lambda: {"present": 0, "total": 0})
        for record in AttendanceRecord.query.filter_by(
            organization_id=organization_id,
            teacher_id=teacher.id,
        ).all():
            totals = attendance_totals[record.course_id]
            totals["total"] += 1
            if record.status == "present":
                totals["present"] += 1
        assessments = (
            Assessment.query.filter(
                Assessment.organization_id == organization_id,
                Assessment.course_id.in_(course_by_id),
            ).all()
            if course_by_id
            else []
        )
        assessment_ids = [assessment.id for assessment in assessments]
        assessment_map = {assessment.id: assessment for assessment in assessments}
        mark_values = defaultdict(list)
        for mark in Mark.query.filter(
            Mark.organization_id == organization_id,
            Mark.assessment_id.in_(assessment_ids),
        ).all() if assessment_ids else []:
            assessment = assessment_map.get(mark.assessment_id)
            if assessment and assessment.total_marks:
                mark_values[assessment.course_id].append(
                    float(mark.marks_obtained / assessment.total_marks * 100)
                )
        combined = {}
        for course in relational_courses:
            stats = {}
            attendance_stats = attendance_totals.get(course.id)
            if attendance_stats and attendance_stats["total"]:
                stats["attendance_percent"] = round(
                    attendance_stats["present"] / attendance_stats["total"] * 100,
                    2,
                )
            if mark_values.get(course.id):
                stats["avg_marks"] = round(
                    sum(mark_values[course.id]) / len(mark_values[course.id]),
                    2,
                )
            if stats:
                combined[course.code] = stats
        all_attendance = [
            value["attendance_percent"] for value in combined.values()
            if "attendance_percent" in value
        ]
        all_marks = [
            value["avg_marks"] for value in combined.values()
            if "avg_marks" in value
        ]
        return jsonify(
            {
                "status": "ok",
                "analytics": {
                    "overall_attendance_avg": round(
                        sum(all_attendance) / len(all_attendance), 2
                    )
                    if all_attendance
                    else 0,
                    "overall_marks_avg": round(
                        sum(all_marks) / len(all_marks), 2
                    )
                    if all_marks
                    else 0,
                    "course_summary": combined,
                },
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# --------------------------
# 9️⃣ Upload Resource
# --------------------------
@teacher_bp.route("/upload-resource", methods=["POST"])
@jwt_required()
@role_required("Teacher")
@limiter.limit("10 per minute")
def upload_resource():
    """Upload course resource file"""
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")

    data = request.get_json(silent=True) or {}
    is_video = data.get("type") == "video"
    file = request.files.get("file")
    course_id = data.get("course_id") if is_video else request.form.get("course_id")
    resource_type = data.get("type") if is_video else request.form.get("resource_type", "notes")
    description = data.get("description", "") if is_video else request.form.get("description", "")
    title = data.get("title", "") if is_video else request.form.get("title", "")

    if not course_id:
        return jsonify(error_response("course_id is required")), 400

    # Verify teacher is assigned to course
    if not is_teacher_assigned(teacher_id, course_id):
        return jsonify(error_response("Unauthorized: Not assigned to this course")), 403

    if is_video:
        video_url = data.get("video_url", "")
        try:
            parsed_video_url = urlsplit(video_url) if isinstance(video_url, str) else None
        except ValueError:
            parsed_video_url = None
        if (
            not parsed_video_url
            or parsed_video_url.scheme != "https"
            or not parsed_video_url.hostname
            or parsed_video_url.username
            or parsed_video_url.password
        ):
            return jsonify(error_response("A valid HTTPS video URL is required")), 400
        if not isinstance(title, str) or not title.strip():
            return jsonify(error_response("Resource title is required")), 400
        file_record = {
            "file_id": str(uuid4()),
            "title": sanitize_input(title),
            "resource_type": "video",
            "video_url": video_url,
            "description": sanitize_input(description),
            "related_id": course_id,
            "uploaded_by": teacher_id,
            "uploaded_at": datetime.utcnow(),
            "is_active": True,
        }
        if _postgres_enabled():
            from models.relational import LearningResource

            teacher, organization_id = _relational_teacher_records()
            course = _relational_course(course_id)
            if not teacher or not course or course.organization_id != organization_id:
                return jsonify(error_response("Course not found")), 404
            resource = LearningResource(
                organization_id=organization_id,
                course_id=course.id,
                uploaded_by_id=teacher.id,
                title=file_record["title"],
                resource_type="video",
                external_url=video_url,
                metadata_json={
                    "description": file_record["description"],
                    "download_count": 0,
                },
            )
            try:
                db.session.add(resource)
                db.session.commit()
            except Exception:
                db.session.rollback()
                current_app.logger.exception("PostgreSQL video resource creation failed")
                return jsonify(error_response("Resource could not be saved")), 500
            return jsonify(
                success_response(
                    data={"file_id": str(resource.id), "filename": resource.title},
                    message="Video link added successfully",
                )
            ), 201
        return jsonify(error_response("PostgreSQL resource storage is unavailable")), 503

    if not file:
        return jsonify(error_response("No file provided")), 400

    # Validate file
    is_valid, error_msg = validate_file_upload(file, ['document', 'presentation', 'spreadsheet', 'image'])
    if not is_valid:
        return jsonify(error_response(error_msg)), 400

    # Create file record
    file_record = create_file_record(file, teacher_id, resource_type, course_id, description)
    file_record["title"] = sanitize_input(title or file_record["original_filename"])

    # Save file
    try:
        if not _postgres_enabled():
            return jsonify(error_response("PostgreSQL resource storage is unavailable")), 503
        from services.storage import get_storage_provider

        data = file.read()
        provider = get_storage_provider(current_app)
        teacher_placeholder, organization_id_placeholder = _relational_teacher_records()
        if not teacher_placeholder or not organization_id_placeholder:
            return jsonify(error_response("Teacher not found")), 404
        file_path = provider.save(
            data,
            institution_id=str(organization_id_placeholder),
            category="resources",
            filename=file_record["unique_filename"],
        )
    except Exception as e:
        return jsonify(error_response(f"File save failed: {str(e)}")), 500

    # Add file path to record
    file_record['file_path'] = file_path

    if _postgres_enabled():
        from models.relational import LearningResource

        teacher, organization_id = _relational_teacher_records()
        course = _relational_course(course_id)
        if not teacher or not course or course.organization_id != organization_id:
            return jsonify(error_response("Course not found")), 404
        storage_key = file_path
        resource = LearningResource(
            organization_id=organization_id,
            course_id=course.id,
            uploaded_by_id=teacher.id,
            title=file_record["title"],
            resource_type=resource_type,
            storage_key=storage_key,
            metadata_json={
                "original_filename": file_record["original_filename"],
                "unique_filename": file_record["unique_filename"],
                "description": file_record["description"],
                "extension": file_record["extension"],
                "category": file_record["category"],
                "size_bytes": file_record["size_bytes"],
                "content_type": file_record["content_type"],
                "file_hash": file_record["file_hash"],
                "download_count": 0,
            },
        )
        try:
            db.session.add(resource)
            from models.relational import FileAsset
            from services.storage import get_storage_provider

            provider = get_storage_provider(current_app)
            metadata = provider.get_metadata(storage_key)
            db.session.add(FileAsset(
                organization_id=organization_id,
                uploader_id=teacher.id,
                original_filename=file_record["original_filename"],
                safe_filename=file_record["unique_filename"],
                storage_key=storage_key,
                size_bytes=metadata["size"],
                mime_type=metadata.get("mime_type"),
                category="resources",
                sha256=metadata.get("sha256"),
            ))
            db.session.commit()
        except Exception:
            db.session.rollback()
            try:
                get_storage_provider(current_app).delete(storage_key)
            except Exception:
                current_app.logger.exception(
                    "Unable to remove uncommitted resource upload %s",
                    file_path,
                )
            current_app.logger.exception("PostgreSQL file resource creation failed")
            return jsonify(error_response("Resource could not be saved")), 500
        return jsonify(
            success_response(
                data={
                    "file_id": str(resource.id),
                    "filename": file_record["original_filename"],
                },
                message="Resource uploaded successfully",
            )
        ), 201

    return jsonify(error_response("PostgreSQL resource storage is unavailable")), 503


# --------------------------
# 🔟 Get Resources
# --------------------------
@teacher_bp.route("/resources", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def get_resources():
    """Get all resources uploaded by teacher"""
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")

    course_id = request.args.get("course_id")
    resource_type = request.args.get("resource_type")

    query = {"uploaded_by": teacher_id, "is_active": True}
    if course_id:
        query["related_id"] = course_id
    if resource_type:
        query["resource_type"] = resource_type

    if _postgres_enabled():
        from models.relational import LearningResource

        teacher, organization_id = _relational_teacher_records()
        if not teacher:
            return jsonify(error_response("Teacher not found")), 404
        relational_query = LearningResource.query.filter_by(
            organization_id=organization_id,
            uploaded_by_id=teacher.id,
            is_active=True,
        )
        if course_id:
            course = _relational_course(course_id)
            if not course:
                return jsonify(error_response("Course not found")), 404
            if not _relational_teacher_assignment(teacher, course):
                return jsonify(error_response("You are not assigned to this course")), 403
            relational_query = relational_query.filter_by(course_id=course.id)
        if resource_type:
            relational_query = relational_query.filter_by(
                resource_type=resource_type
            )
        resources = relational_query.order_by(
            LearningResource.created_at.desc()
        ).all()
        courses = {
            course.id: course
            for course in _relational_course_query(organization_id).all()
        }
        return jsonify(
            success_response(
                data={
                    "resources": [
                        {
                            "file_id": str(resource.id),
                            "resource_id": str(resource.id),
                            "title": resource.title,
                            "type": resource.resource_type,
                            "resource_type": resource.resource_type,
                            "upload_date": resource.created_at,
                            "course_id": courses[resource.course_id].code,
                            "course_name": courses[resource.course_id].name,
                            "description": (resource.metadata_json or {}).get(
                                "description", ""
                            ),
                            "external_url": resource.external_url,
                        }
                        for resource in resources
                    ]
                }
            )
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# --------------------------
# 1️⃣1️⃣ Delete Resource
# --------------------------
@teacher_bp.route("/resource/<file_id>", methods=["DELETE"])
@jwt_required()
@role_required("Teacher")
def delete_resource(file_id):
    """Delete uploaded resource"""
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")

    if _postgres_enabled():
        from uuid import UUID
        from models.relational import Course, LearningResource

        try:
            resource_id = UUID(str(file_id))
        except ValueError:
            return jsonify(error_response("Resource not found or unauthorized")), 404
        teacher, organization_id = _relational_teacher_records()
        resource = LearningResource.query.filter_by(
            id=resource_id,
            organization_id=organization_id,
            uploaded_by_id=getattr(g, "user_id", None),
            is_active=True,
        ).first()
        if not teacher or not resource:
            return jsonify(error_response("Resource not found or unauthorized")), 404
        resource.is_active = False
        try:
            from services.storage import get_storage_provider
            from models.relational import FileAsset
            get_storage_provider(current_app).delete(resource.storage_key)
            FileAsset.query.filter_by(
                organization_id=organization_id,
                storage_key=resource.storage_key,
            ).delete(synchronize_session=False)
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL resource deletion failed")
            return jsonify(error_response("Resource could not be deleted")), 500
        return jsonify(
            success_response(message="Resource deleted successfully")
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@teacher_bp.route("/download-resource/<file_id>", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def download_resource(file_id):
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
    if _postgres_enabled():
        from uuid import UUID
        from models.relational import Course, LearningResource

        try:
            resource_id = UUID(str(file_id))
        except ValueError:
            return jsonify(error_response("Resource file not found")), 404
        teacher, organization_id = _relational_teacher_records()
        resource = LearningResource.query.filter_by(
            id=resource_id,
            organization_id=organization_id,
            uploaded_by_id=getattr(g, "user_id", None),
            is_active=True,
        ).first()
        if not teacher or not resource or resource.resource_type == "video":
            return jsonify(error_response("Resource file not found")), 404
        course = db.session.get(Course, resource.course_id)
        if not course or not _relational_teacher_assignment(teacher, course):
            return jsonify(error_response("You are not assigned to this course")), 403
        if not resource.storage_key:
            return jsonify(error_response("Resource file is missing from storage")), 404
        try:
            from services.storage import get_storage_provider
            provider = get_storage_provider(current_app)
            data = provider.read(resource.storage_key)
        except FileNotFoundError:
            return jsonify(error_response("Resource file is missing from storage")), 404
        except (ValueError, OSError):
            return jsonify(error_response("Invalid resource path")), 400
        metadata = resource.metadata_json or {}
        metadata["download_count"] = int(metadata.get("download_count", 0)) + 1
        resource.metadata_json = metadata
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL resource download update failed")
            return jsonify(error_response("Resource could not be downloaded")), 500
        return send_file(
            BytesIO(data),
            as_attachment=True,
            download_name=metadata.get("original_filename", resource.title),
        )
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# --------------------------
# 1️⃣2️⃣ Create Announcement
# --------------------------
@teacher_bp.route("/announcement", methods=["POST"])
@jwt_required()
@role_required("Teacher")
@limiter.limit("20 per minute")
def create_announcement():
    """Create announcement for course"""
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")

    data = request.get_json() or {}

    course_id = data.get("course_id")
    title = data.get("title")
    content = data.get("content")
    priority = data.get("priority", "normal")

    if not all([course_id, title, content]):
        return jsonify(error_response("course_id, title, and content are required")), 400

    # Verify teacher is assigned to course
    if not is_teacher_assigned(teacher_id, course_id):
        return jsonify(error_response("Unauthorized: Not assigned to this course")), 403

    # Validate priority
    is_valid, error_msg = validate_choice(priority, ["low", "normal", "high", "urgent"])
    if not is_valid:
        return jsonify(error_response(error_msg)), 400
    if _postgres_enabled():
        from models.relational import Announcement

        teacher, organization_id = _relational_teacher_records()
        course = _relational_course(course_id)
        if not teacher or not course or course.organization_id != organization_id:
            return jsonify(error_response("Course not found")), 404
        if not _relational_teacher_assignment(teacher, course):
            return jsonify(
                error_response("Unauthorized: Not assigned to this course")
            ), 403
        announcement = Announcement(
            organization_id=organization_id,
            course_id=course.id,
            created_by_id=teacher.id,
            title=sanitize_input(title),
            content=sanitize_input(content, max_length=2000),
            priority=priority,
            is_active=True,
            published_at=datetime.utcnow(),
        )
        try:
            db.session.add(announcement)
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL announcement creation failed")
            return jsonify(error_response("Announcement could not be created")), 500
        return jsonify(
            success_response(
                data={"announcement_id": str(announcement.id)},
                message="Announcement created successfully",
            )
        ), 201
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# --------------------------
# 1️⃣3️⃣ Get Announcements
# --------------------------
@teacher_bp.route("/announcements", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def get_announcements():
    """Get all announcements by teacher"""
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")

    course_id = request.args.get("course_id")
    if _postgres_enabled():
        from models.relational import Announcement

        teacher, organization_id = _relational_teacher_records()
        if not teacher:
            return jsonify(error_response("Teacher not found")), 404
        query = Announcement.query.filter_by(
            organization_id=organization_id,
            created_by_id=teacher.id,
            is_active=True,
        )
        if course_id:
            course = _relational_course(course_id)
            if not course:
                return jsonify(error_response("Course not found")), 404
            if not _relational_teacher_assignment(teacher, course):
                return jsonify(
                    error_response("Unauthorized: Not assigned to this course")
                ), 403
            query = query.filter_by(course_id=course.id)
        announcements = query.order_by(Announcement.created_at.desc()).all()
        courses = {
            course.id: course
            for course in _relational_course_query(organization_id).all()
        }
        return jsonify(
            success_response(
                data={
                    "announcements": [
                        {
                            "announcement_id": str(announcement.id),
                            "course_id": (
                                courses[announcement.course_id].code
                                if announcement.course_id in courses
                                else None
                            ),
                            "title": announcement.title,
                            "content": announcement.content,
                            "priority": announcement.priority,
                            "created_by": teacher.public_id or str(teacher.id),
                            "created_at": announcement.published_at
                            or announcement.created_at,
                            "is_active": announcement.is_active,
                        }
                        for announcement in announcements
                    ]
                }
            )
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# --------------------------
# 1️⃣4️⃣ Bulk Attendance Upload
# --------------------------
@teacher_bp.route("/attendance/bulk", methods=["POST"])
@jwt_required()
@role_required("Teacher")
@limiter.limit("5 per minute")
def bulk_attendance():
    """Upload attendance for multiple students at once"""
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")

    data = request.get_json() or {}
    records = data.get("records", [])

    if not records:
        return jsonify(error_response("No records provided")), 400

    # Validate all records
    valid, invalid = validate_bulk_attendance(records)

    if not valid:
        return jsonify(error_response(
            "All records are invalid",
            errors=invalid
        )), 400

    if _postgres_enabled():
        from sqlalchemy.exc import IntegrityError
        from models.relational import AttendanceRecord

        teacher, organization_id = _relational_teacher_records()
        if not teacher:
            return jsonify(error_response("Teacher not found")), 404
        prepared = []
        for record in valid:
            course = _relational_course(record["course_id"])
            student = _relational_user(record["student_id"], "Student")
            if not course or course.organization_id != organization_id:
                return jsonify(
                    error_response(
                        f"Course not found: {record['course_id']}"
                    )
                ), 404
            if not _relational_teacher_assignment(teacher, course):
                return jsonify(
                    error_response(
                        f"Unauthorized: Not assigned to course {record['course_id']}"
                    )
                ), 403
            if (
                not student
                or not _relational_student_enrolled(student, course)
            ):
                return jsonify(
                    error_response(
                        "Student is not enrolled in the assigned course"
                    )
                ), 403
            prepared.append(
                AttendanceRecord(
                    organization_id=organization_id,
                    student_id=student.id,
                    course_id=course.id,
                    teacher_id=teacher.id,
                    attended_on=datetime.strptime(
                        record["date"], "%Y-%m-%d"
                    ).date(),
                    period=str(record["period"]),
                    status=record["status"].lower(),
                    notes=record.get("remark"),
                )
            )
        try:
            db.session.add_all(prepared)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify(
                error_response(
                    "One or more attendance sessions already exist"
                )
            ), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception(
                "PostgreSQL bulk attendance upload failed"
            )
            return jsonify(error_response("Attendance could not be uploaded")), 500
        response_data = {"inserted": len(prepared), "failed": len(invalid)}
        if invalid:
            response_data["errors"] = invalid
        return jsonify(
            success_response(
                data=response_data,
                message=f"Bulk upload complete. {len(prepared)} records inserted.",
            )
        ), 201
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# --------------------------
# 1️⃣5️⃣ Bulk Marks Upload
# --------------------------
@teacher_bp.route("/marks/bulk", methods=["POST"])
@jwt_required()
@role_required("Teacher")
@limiter.limit("5 per minute")
def bulk_marks():
    """Upload marks for multiple students at once"""
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")

    data = request.get_json() or {}
    records = data.get("records", [])

    if not records:
        return jsonify(error_response("No records provided")), 400

    # Validate all records
    valid, invalid = validate_bulk_marks(records)

    if not valid:
        return jsonify(error_response(
            "All records are invalid",
            errors=invalid
        )), 400

    if _postgres_enabled():
        from sqlalchemy.exc import IntegrityError
        from models.relational import Assessment, Mark

        teacher, organization_id = _relational_teacher_records()
        if not teacher:
            return jsonify(error_response("Teacher not found")), 404
        assessment_defs = {}
        prepared_marks = []
        for record in valid:
            try:
                obtained = Decimal(str(record["marks_obtained"]))
                total = Decimal(str(record["total_marks"]))
            except Exception:
                return jsonify(error_response("Marks must be valid decimal values")), 400
            if (
                not obtained.is_finite()
                or not total.is_finite()
                or total <= 0
                or obtained < 0
                or obtained > total
            ):
                return jsonify(error_response("Marks are outside the allowed range")), 400
            course = _relational_course(record["course_id"])
            student = _relational_user(record["student_id"], "Student")
            if not course or course.organization_id != organization_id:
                return jsonify(
                    error_response(
                        f"Course not found: {record['course_id']}"
                    )
                ), 404
            if not _relational_teacher_assignment(teacher, course):
                return jsonify(
                    error_response(
                        f"Unauthorized: Not assigned to course {record['course_id']}"
                    )
                ), 403
            if not student or not _relational_student_enrolled(student, course):
                return jsonify(
                    error_response(
                        "Student is not enrolled in the assigned course"
                    )
                ), 403
            key = (course.id, record["assessment"])
            existing_definition = assessment_defs.get(key)
            if existing_definition is not None and existing_definition != total:
                return jsonify(
                    error_response(
                        "An assessment must use the same total marks for all records"
                    )
                ), 422
            assessment_defs[key] = total
            prepared_marks.append(
                (student, course, record, obtained, total)
            )
        try:
            assessment_by_key = {}
            for key, total in assessment_defs.items():
                course_id, assessment_type = key
                assessment = Assessment.query.filter_by(
                    organization_id=organization_id,
                    course_id=course_id,
                    name=assessment_type,
                ).with_for_update().first()
                if assessment and assessment.total_marks != total:
                    db.session.rollback()
                    return jsonify(
                        error_response(
                            "Assessment total marks conflict with an existing assessment"
                        )
                    ), 409
                if not assessment:
                    assessment = Assessment(
                        organization_id=organization_id,
                        course_id=course_id,
                        created_by_id=teacher.id,
                        name=assessment_type,
                        assessment_type=assessment_type,
                        total_marks=total,
                    )
                    db.session.add(assessment)
                    db.session.flush()
                assessment_by_key[key] = assessment
            db.session.add_all(
                [
                    Mark(
                        organization_id=organization_id,
                        assessment_id=assessment_by_key[
                            (course.id, record["assessment"])
                        ].id,
                        student_id=student.id,
                        marks_obtained=obtained,
                        feedback=record.get("remarks"),
                    )
                    for student, course, record, obtained, _total in prepared_marks
                ]
            )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify(
                error_response(
                    "One or more students already have marks for this assessment"
                )
            ), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL bulk marks upload failed")
            return jsonify(error_response("Marks could not be uploaded")), 500
        response_data = {"inserted": len(prepared_marks), "failed": len(invalid)}
        if invalid:
            response_data["errors"] = invalid
        return jsonify(
            success_response(
                data=response_data,
                message=f"Bulk upload complete. {len(prepared_marks)} records inserted.",
            )
        ), 201
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@teacher_bp.route("/my-courses", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def list_teacher_courses():
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
    if _postgres_enabled():
        from models.relational import Course, Enrollment, TeacherAssignment

        teacher, organization_id = _relational_teacher_records()
        if not teacher:
            return jsonify({"error": "Teacher not found"}), 404
        assignments = TeacherAssignment.query.filter_by(
            organization_id=organization_id,
            teacher_id=teacher.id,
        ).all()
        course_ids = [assignment.course_id for assignment in assignments]
        courses = (
            Course.query.filter(
                Course.organization_id == organization_id,
                Course.id.in_(course_ids),
            )
            .order_by(Course.name)
            .all()
            if course_ids
            else []
        )
        return jsonify(
            [
                {
                    "course_id": course.code,
                    "course_name": course.name,
                    "course_code": course.code,
                    "name": course.name,
                    "code": course.code,
                    "student_count": Enrollment.query.filter_by(
                        organization_id=organization_id,
                        course_id=course.id,
                        status="active",
                    ).count(),
                }
                for course in courses
            ]
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@teacher_bp.route("/course-students/<course_id>", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def list_course_students(course_id):
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
    if _postgres_enabled():
        from extensions import db
        from models.relational import Enrollment, User

        teacher, organization_id = _relational_teacher_records()
        course = _relational_course(course_id)
        if not teacher or not course:
            return jsonify(error_response("Course not found")), 404
        if not _relational_teacher_assignment(teacher, course):
            return jsonify(error_response("You are not assigned to this course")), 403
        enrollments = (
            Enrollment.query.join(User, Enrollment.student_id == User.id)
            .filter(
                Enrollment.organization_id == organization_id,
                Enrollment.course_id == course.id,
                Enrollment.status == "active",
                User.organization_id == organization_id,
            )
            .order_by(User.full_name)
            .all()
        )
        students = [
            {
                **_relational_student_payload(db_student),
                "enrolled_courses": [course.code],
            }
            for enrollment in enrollments
            if (db_student := db.session.get(User, enrollment.student_id))
        ]
        return jsonify(students), 200

    if not is_teacher_assigned(teacher_id, course_id):
        return jsonify(error_response("You are not assigned to this course")), 403
    students = [
        {**student, "student_id": student.get("user_id")}
        for student in _teacher_course_students(course_id)
    ]
    return jsonify(students), 200


@teacher_bp.route("/all-students", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def list_teacher_students():
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
    if _postgres_enabled():
        from extensions import db
        from models.relational import Enrollment, TeacherAssignment, User

        teacher, organization_id = _relational_teacher_records()
        if not teacher:
            return jsonify({"error": "Teacher not found"}), 404
        course_ids = [
            assignment.course_id
            for assignment in TeacherAssignment.query.filter_by(
                organization_id=organization_id,
                teacher_id=teacher.id,
            ).all()
        ]
        enrollments = (
            Enrollment.query.join(User, Enrollment.student_id == User.id)
            .filter(
                Enrollment.organization_id == organization_id,
                Enrollment.course_id.in_(course_ids),
                Enrollment.status == "active",
                User.organization_id == organization_id,
            )
            .all()
            if course_ids
            else []
        )
        students = {
            student.id: student
            for enrollment in enrollments
            if (student := db.session.get(User, enrollment.student_id))
        }
        return jsonify(
            [
                {
                    **_relational_student_payload(student),
                    "student_id": student.public_id or str(student.id),
                }
                for student in students.values()
            ]
        ), 200

    course_ids = get_teacher_courses(teacher_id)
    students_by_id = {}
    for course_id in course_ids:
        for student in _teacher_course_students(course_id):
            students_by_id[student["user_id"]] = student
    return jsonify([
        {**student, "student_id": student.get("user_id")}
        for student in students_by_id.values()
    ]), 200


@teacher_bp.route("/attendance-history", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def teacher_attendance_history():
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
    if _postgres_enabled():
        from models.relational import AttendanceRecord, Course
        from extensions import db

        teacher, organization_id = _relational_teacher_records()
        if not teacher:
            return jsonify({"error": "Teacher not found"}), 404
        records = AttendanceRecord.query.filter_by(
            organization_id=organization_id,
            teacher_id=teacher.id,
        ).order_by(
            AttendanceRecord.attended_on.desc(),
            AttendanceRecord.period,
        ).all()
        grouped = {}
        course_names = {}
        for record in records:
            key = (record.course_id, record.attended_on, record.period)
            row = grouped.setdefault(
                key,
                {
                    "course_id": None,
                    "date": record.attended_on.isoformat(),
                    "period": int(record.period),
                    "present_count": 0,
                    "absent_count": 0,
                    "attendance_count": 0,
                },
            )
            row["attendance_count"] += 1
            if record.status == "present":
                row["present_count"] += 1
            elif record.status == "absent":
                row["absent_count"] += 1
            if record.course_id not in course_names:
                course = db.session.get(Course, record.course_id)
                course_names[record.course_id] = (
                    (course.code, course.name) if course else ("", "")
                )
            row["course_id"], row["course_name"] = course_names[record.course_id]
        return jsonify(list(grouped.values())), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@teacher_bp.route("/marks-history", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def teacher_marks_history():
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
    if _postgres_enabled():
        from models.relational import Assessment, Course, Mark, TeacherAssignment
        from extensions import db

        teacher, organization_id = _relational_teacher_records()
        if not teacher:
            return jsonify({"error": "Teacher not found"}), 404
        assignments = TeacherAssignment.query.filter_by(
            organization_id=organization_id,
            teacher_id=teacher.id,
        ).all()
        course_ids = [assignment.course_id for assignment in assignments]
        assessments = (
            Assessment.query.filter(
                Assessment.organization_id == organization_id,
                Assessment.course_id.in_(course_ids),
            )
            .order_by(Assessment.created_at.desc())
            .all()
            if course_ids
            else []
        )
        grouped = []
        for assessment in assessments:
            course = db.session.get(Course, assessment.course_id)
            grouped.append(
                {
                    "course_id": course.code if course else "",
                    "course_name": course.name if course else "",
                    "assessment_type": assessment.name,
                    "date": assessment.created_at.date().isoformat(),
                    "total_marks": float(assessment.total_marks),
                    "student_count": Mark.query.filter_by(
                        organization_id=organization_id,
                        assessment_id=assessment.id,
                    ).count(),
                }
            )
        return jsonify(grouped), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


def _serialize_teacher_message(message):
    if _postgres_enabled():
        from models.relational import User

        sender = db.session.get(User, message.sender_id)
        recipient = db.session.get(User, message.receiver_id)
        return {
            "message_id": str(message.id),
            "sender_id": sender.public_id or str(sender.id) if sender else str(message.sender_id),
            "receiver_id": recipient.public_id or str(recipient.id)
            if recipient
            else str(message.receiver_id),
            "sender_name": sender.full_name if sender else str(message.sender_id),
            "recipient_name": recipient.full_name
            if recipient
            else str(message.receiver_id),
            "subject": message.subject or "",
            "content": message.content,
            "created_at": message.created_at,
            "is_read": message.read_at is not None,
        }
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@teacher_bp.route("/send-message", methods=["POST"])
@jwt_required()
@role_required("Teacher")
@limiter.limit("30 per minute")
def teacher_send_message():
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
    data = request.get_json() or {}
    recipient_type = data.get("recipient_type")
    recipient_id = data.get("recipient_id")
    subject = sanitize_input(data.get("subject", ""))
    content = sanitize_input(data.get("content", ""))
    if recipient_type not in {"student", "course"} or not recipient_id or not content:
        return jsonify(error_response("Recipient and message content are required")), 400
    if _postgres_enabled():
        from models.relational import DirectMessage

        teacher, organization_id = _relational_teacher_records()
        if not teacher:
            return jsonify(error_response("Teacher not found")), 404
        if recipient_type == "course":
            course = _relational_course(recipient_id)
            if not course or course.organization_id != organization_id:
                return jsonify(error_response("Course not found")), 404
            if not _relational_teacher_assignment(teacher, course):
                return jsonify(error_response("You are not assigned to this course")), 403
            recipients = [
                _relational_user(student["user_id"], "Student")
                for student in _teacher_course_students(recipient_id)
            ]
        else:
            student = _relational_user(recipient_id, "Student")
            assigned_course_ids = [
                course_id for course_id in get_teacher_courses(teacher_id)
            ]
            if not student or not any(
                _relational_student_enrolled(student, course)
                for course_id in assigned_course_ids
                if (course := _relational_course(course_id))
            ):
                return jsonify(error_response("Student is not enrolled in your courses")), 403
            recipients = [student]
        recipients = [recipient for recipient in recipients if recipient]
        if not recipients:
            return jsonify(error_response("No students are enrolled in this course")), 400
        try:
            db.session.add_all(
                [
                    DirectMessage(
                        organization_id=organization_id,
                        sender_id=teacher.id,
                        receiver_id=recipient.id,
                        subject=subject,
                        content=content,
                    )
                    for recipient in recipients
                ]
            )
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL teacher message send failed")
            return jsonify(error_response("Message could not be sent")), 500
        return jsonify({"status": "ok", "sent": len(recipients)}), 201
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@teacher_bp.route("/messages/inbox", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def teacher_message_inbox():
    teacher_id = get_jwt_identity()
    if _postgres_enabled():
        from models.relational import DirectMessage

        teacher, organization_id = _relational_teacher_records()
        if not teacher:
            return jsonify({"error": "Teacher not found"}), 404
        messages = DirectMessage.query.filter_by(
            organization_id=organization_id,
            receiver_id=teacher.id,
        ).order_by(DirectMessage.created_at.desc()).all()
        return jsonify([_serialize_teacher_message(message) for message in messages]), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@teacher_bp.route("/messages/sent", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def teacher_sent_messages():
    teacher_id = get_jwt_identity()
    if _postgres_enabled():
        from models.relational import DirectMessage

        teacher, organization_id = _relational_teacher_records()
        if not teacher:
            return jsonify({"error": "Teacher not found"}), 404
        messages = DirectMessage.query.filter_by(
            organization_id=organization_id,
            sender_id=teacher.id,
        ).order_by(DirectMessage.created_at.desc()).all()
        return jsonify([_serialize_teacher_message(message) for message in messages]), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@teacher_bp.route("/messages/<message_id>", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def teacher_message_detail(message_id):
    teacher_id = get_jwt_identity()
    if _postgres_enabled():
        from uuid import UUID
        from sqlalchemy import or_
        from models.relational import DirectMessage

        try:
            parsed_id = UUID(str(message_id))
        except ValueError:
            return jsonify(error_response("Message not found")), 404
        teacher, organization_id = _relational_teacher_records()
        if not teacher:
            return jsonify(error_response("Message not found")), 404
        message = DirectMessage.query.filter(
            DirectMessage.id == parsed_id,
            DirectMessage.organization_id == organization_id,
            or_(
                DirectMessage.sender_id == teacher.id,
                DirectMessage.receiver_id == teacher.id,
            ),
        ).first()
        if not message:
            return jsonify(error_response("Message not found")), 404
        if message.receiver_id == teacher.id and message.read_at is None:
            message.read_at = datetime.utcnow()
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()
                current_app.logger.exception("PostgreSQL message read update failed")
                return jsonify(error_response("Message could not be marked as read")), 500
        return jsonify(_serialize_teacher_message(message)), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# --------------------------
# 1️⃣6️⃣ Get Student Performance Analysis
# --------------------------
@teacher_bp.route("/student/<student_id>/performance", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def get_student_performance(student_id):
    """Get detailed performance analysis for a student"""
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")

    course_id = request.args.get("course_id")
    if not course_id:
        return jsonify(error_response("course_id is required")), 400
    if _postgres_enabled():
        from models.relational import Assessment, AttendanceRecord, Mark

        teacher, organization_id = _relational_teacher_records()
        student = _relational_user(student_id, "Student")
        course = _relational_course(course_id)
        if not student:
            return jsonify(error_response("Student not found")), 404
        if not teacher or not course or course.organization_id != organization_id:
            return jsonify(error_response("Course not found")), 404
        if not _relational_teacher_assignment(teacher, course):
            return jsonify(error_response("Unauthorized: Not assigned to this course")), 403
        if not _relational_student_enrolled(student, course):
            return jsonify(error_response("Student is not enrolled in this course")), 403
        marks = (
            Mark.query.join(Assessment, Mark.assessment_id == Assessment.id)
            .filter(
                Mark.organization_id == organization_id,
                Mark.student_id == student.id,
                Assessment.course_id == course.id,
            )
            .all()
        )
        assessments = {
            assessment.id: assessment
            for assessment in Assessment.query.filter_by(
                organization_id=organization_id,
                course_id=course.id,
            ).all()
        }
        marks_records = [
            {
                "assessment": assessments[mark.assessment_id].name,
                "marks_obtained": float(mark.marks_obtained),
                "total_marks": float(
                    assessments[mark.assessment_id].total_marks
                ),
                "percentage": round(
                    float(
                        mark.marks_obtained
                        / assessments[mark.assessment_id].total_marks
                        * 100
                    ),
                    2,
                ),
                "date": mark.created_at.date().isoformat(),
            }
            for mark in marks
        ]
        attendance_records = [
            {
                "course_id": course.code,
                "student_id": student.public_id or str(student.id),
                "date": record.attended_on.isoformat(),
                "period": int(record.period),
                "status": record.status,
            }
            for record in AttendanceRecord.query.filter_by(
                organization_id=organization_id,
                student_id=student.id,
                course_id=course.id,
            ).all()
        ]
        return jsonify(
            success_response(
                data={
                    "student_id": student.public_id or str(student.id),
                    "performance_analysis": get_student_performance_analysis(
                        marks_records
                    ),
                    "attendance_summary": get_attendance_summary(
                        attendance_records
                    ),
                }
            )
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503
