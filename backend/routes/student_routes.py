from flask import Blueprint, g, jsonify, request, send_file
from flask import current_app
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime
from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import inch
from uuid import uuid4
from extensions import mongo
from middleware.auth_middleware import role_required
from models.marks_model import calculate_grade

student_bp = Blueprint("student_bp", __name__)


def _relational_student():
    if current_app.config.get("DATABASE_BACKEND") != "postgres":
        return None
    from extensions import db
    from models.relational import User

    student = db.session.get(User, getattr(g, "user_id", None))
    if not student or student.role != "Student" or not student.organization_id:
        return None
    return student


def _relational_student_courses(student):
    from extensions import db
    from models.relational import Course, Enrollment

    course_ids = [
        enrollment.course_id
        for enrollment in Enrollment.query.filter_by(
            organization_id=student.organization_id,
            student_id=student.id,
            status="active",
        ).all()
    ]
    if course_ids:
        return Course.query.filter(
            Course.organization_id == student.organization_id,
            Course.id.in_(course_ids),
            Course.is_active.is_(True),
        ).order_by(Course.name).all()

    period_id = (student.profile or {}).get("academic_period_id")
    if not period_id:
        return []
    try:
        from uuid import UUID

        period_id = UUID(str(period_id))
    except ValueError:
        return []
    return Course.query.filter_by(
        organization_id=student.organization_id,
        department_id=student.department_id,
        academic_period_id=period_id,
        is_active=True,
    ).order_by(Course.name).all()


def _relational_student_course_payload(student):
    from extensions import db
    from models.relational import AttendanceRecord, TeacherAssignment, User

    courses = _relational_student_courses(student)
    payload = []
    for course in courses:
        assignment = TeacherAssignment.query.filter_by(
            organization_id=student.organization_id,
            course_id=course.id,
        ).first()
        teacher = (
            db.session.get(User, assignment.teacher_id)
            if assignment
            else None
        )
        attendance = AttendanceRecord.query.filter_by(
            organization_id=student.organization_id,
            student_id=student.id,
            course_id=course.id,
        ).all()
        present = sum(record.status.lower() == "present" for record in attendance)
        payload.append(
            {
                "course_id": course.code,
                "name": course.name,
                "code": course.code,
                "course_name": course.name,
                "course_code": course.code,
                "teacher_name": teacher.full_name if teacher else "-",
                "attendance_percentage": round(
                    present * 100 / len(attendance), 2
                )
                if attendance
                else 0,
            }
        )
    return payload


# --------------------------
# 🧠 Helper
# --------------------------
def get_student_courses(student_id):
    user = mongo.db.users.find_one({"user_id": student_id}, {"enrolled_courses": 1, "_id": 0})
    return user.get("enrolled_courses", []) if user else []


def get_student_course_ids(user):
    """Resolve the student's enrolled course IDs without widening department access."""
    course_ids = user.get("enrolled_courses") or []
    department_key = user.get("department_key")
    if course_ids:
        courses = mongo.db.courses.find(
            {"course_id": {"$in": course_ids}, "department_key": department_key},
            {"_id": 0, "course_id": 1},
        )
        return [course["course_id"] for course in courses]

    period = None
    period_id = user.get("year_sem_id")
    if period_id:
        period = mongo.db.years_sems.find_one({"_id": period_id}, {"name": 1})
        if not period and ObjectId.is_valid(str(period_id)):
            period = mongo.db.years_sems.find_one(
                {"_id": ObjectId(str(period_id))},
                {"name": 1},
            )
    if not period or not department_key:
        return []
    courses = mongo.db.courses.find(
        {
            "department_key": department_key,
            "year_sem_name": period.get("name"),
        },
        {"_id": 0, "course_id": 1},
    )
    return [course["course_id"] for course in courses]


def serialize_student_message(message, student_id):
    sender_id = message.get("sender_id")
    receiver_id = message.get("receiver_id")
    contact_id = receiver_id if sender_id == student_id else sender_id
    contact = mongo.db.users.find_one(
        {"user_id": contact_id},
        {"_id": 0, "full_name": 1, "user_id": 1},
    )
    message["message_id"] = message.get("message_id", str(message.get("_id", "")))
    message["sender_name"] = (
        mongo.db.users.find_one({"user_id": sender_id}, {"_id": 0, "full_name": 1}) or {}
    ).get("full_name", sender_id)
    message["recipient_name"] = (contact or {}).get("full_name", contact_id)
    message["content"] = message.get("message", "")
    message["created_at"] = message.get("timestamp")
    message["is_read"] = message.get("status") == "read"
    return message


def _serialize_relational_student_message(message, student_id):
    from extensions import db
    from models.relational import User

    sender = db.session.get(User, message.sender_id)
    recipient = db.session.get(User, message.receiver_id)
    other = recipient if message.sender_id == student_id else sender
    created_at = message.created_at
    return {
        "message_id": str(message.id),
        "sender_id": sender.public_id or str(sender.id) if sender else None,
        "receiver_id": recipient.public_id or str(recipient.id)
        if recipient
        else None,
        "sender_name": sender.full_name if sender else "Unknown",
        "recipient_name": other.full_name if other else "Unknown",
        "subject": message.subject or "",
        "message": message.content,
        "content": message.content,
        "timestamp": created_at.isoformat() if created_at else None,
        "created_at": created_at.isoformat() if created_at else None,
        "status": "read" if message.read_at else "unread",
        "is_read": bool(message.read_at),
    }


@student_bp.route("/profile", methods=["GET"])
@jwt_required()
@role_required("Student")
def student_profile():
    student_id = get_jwt_identity()
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import AcademicPeriod, OrganizationalUnit

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        department = (
            db.session.get(OrganizationalUnit, student.department_id)
            if student.department_id
            else None
        )
        profile = dict(student.profile or {})
        period = None
        period_id = profile.get("academic_period_id")
        if period_id:
            from uuid import UUID

            try:
                period = db.session.get(AcademicPeriod, UUID(str(period_id)))
            except ValueError:
                period = None
        user = {
            **profile,
            "user_id": student.public_id or str(student.id),
            "full_name": student.full_name,
            "email": student.email,
            "role": student.role,
            "is_active": student.is_active,
            "department": department.name if department else "",
            "department_key": department.code if department else "",
            "semester": period.name if period else "",
            "year_sem_id": str(period.id) if period else "",
            "created_at": student.created_at.isoformat()
            if student.created_at
            else None,
        }
        return jsonify(user), 200
    user = mongo.db.users.find_one(
        {"user_id": student_id},
        {"_id": 0, "password": 0},
    )
    if not user:
        return jsonify({"error": "Student not found"}), 404

    department = mongo.db.departments.find_one(
        {"department_key": user.get("department_key")},
        {"_id": 0, "name": 1},
    )
    period = None
    year_sem_id = user.get("year_sem_id")
    if year_sem_id:
        period = mongo.db.years_sems.find_one(
            {"_id": year_sem_id},
            {"_id": 0, "name": 1},
        )

    user["department"] = department.get("name") if department else user.get("department_key", "")
    user["semester"] = period.get("name") if period else ""
    user["year_sem_id"] = str(year_sem_id) if year_sem_id else ""
    return jsonify(user), 200

# --------------------------
# 1️⃣ Student Dashboard
# --------------------------
@student_bp.route("/dashboard", methods=["GET"])
@jwt_required()
@role_required("Student")
def student_dashboard():
    student_id = get_jwt_identity()
    student_id = student_id if isinstance(student_id, str) else student_id.get("user_id")

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import Assessment, AttendanceRecord, Mark, OrganizationalUnit

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        attendance = AttendanceRecord.query.filter_by(
            organization_id=student.organization_id,
            student_id=student.id,
        ).all()
        by_course = {}
        for record in attendance:
            totals = by_course.setdefault(record.course_id, [0, 0])
            totals[1] += 1
            totals[0] += record.status.lower() == "present"
        course_percentages = [
            present * 100 / total for present, total in by_course.values() if total
        ]
        marks = (
            db.session.query(Mark, Assessment)
            .join(
                Assessment,
                (Assessment.id == Mark.assessment_id)
                & (Assessment.organization_id == Mark.organization_id),
            )
            .filter(
                Mark.organization_id == student.organization_id,
                Mark.student_id == student.id,
            )
            .all()
        )
        percentages = [
            float(mark.marks_obtained / assessment.total_marks * 100)
            for mark, assessment in marks
            if assessment.total_marks
        ]
        department = (
            db.session.get(OrganizationalUnit, student.department_id)
            if student.department_id
            else None
        )
        student_info = {
            "user_id": student.public_id or str(student.id),
            "full_name": student.full_name,
            "email": student.email,
            "role": student.role,
            "department_key": department.code if department else "",
        }
        return jsonify(
            {
                "status": "ok",
                "dashboard": {
                    "student_info": student_info,
                    "attendance_avg": round(
                        sum(course_percentages) / len(course_percentages), 2
                    )
                    if course_percentages
                    else 0,
                    "marks_avg": round(sum(percentages) / len(percentages), 2)
                    if percentages
                    else 0,
                    "total_courses": len(_relational_student_courses(student)),
                },
            }
        ), 200

    user = mongo.db.users.find_one({"user_id": student_id}, {"_id": 0, "password": 0})
    if not user:
        return jsonify({"error": "Student not found"}), 404

    # Attendance %
    pipeline = [
        {"$match": {"student_id": student_id}},
        {"$group": {
            "_id": "$course_id",
            "present": {"$sum": {"$cond": [{"$eq": ["$status", "Present"]}, 1, 0]}},
            "total": {"$sum": 1}
        }},
        {"$project": {"attendance_percent": {"$multiply": [{"$divide": ["$present", "$total"]}, 100]}}}
    ]
    att = list(mongo.db.attendance.aggregate(pipeline))
    avg_att = round(sum([a["attendance_percent"] for a in att]) / len(att), 2) if att else 0

    # Performance
    marks = list(mongo.db.marks.find({"student_id": student_id}, {"_id": 0}))
    avg_marks = round(sum([m.get("percentage", 0) for m in marks]) / len(marks), 2) if marks else 0

    return jsonify({
        "status": "ok",
        "dashboard": {
            "student_info": user,
            "attendance_avg": avg_att,
            "marks_avg": avg_marks,
            "total_courses": len(get_student_course_ids(user))
        }
    }), 200


@student_bp.route("/my-courses", methods=["GET"])
@jwt_required()
@role_required("Student")
def my_courses():
    student_id = get_jwt_identity()
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        return jsonify(
            {"courses": _relational_student_course_payload(student)}
        ), 200
    user = mongo.db.users.find_one({"user_id": student_id}, {"_id": 0})
    if not user:
        return jsonify({"error": "Student not found"}), 404

    course_ids = get_student_course_ids(user)
    courses = list(mongo.db.courses.find(
        {"course_id": {"$in": course_ids}, "department_key": user.get("department_key")},
        {"_id": 0},
    ))
    for course in courses:
        course["course_name"] = course.get("name", "")
        course["course_code"] = course.get("code", "")
        course["teacher_name"] = "-"
        assignment = mongo.db.teacher_assignments.find_one(
            {"course_id": course["course_id"], "department_key": user.get("department_key")}
        )
        if assignment:
            teacher = mongo.db.users.find_one(
                {"user_id": assignment.get("teacher_id")},
                {"_id": 0, "full_name": 1},
            )
            if teacher:
                course["teacher_name"] = teacher.get("full_name", "-")

        records = list(mongo.db.attendance.find(
            {"student_id": student_id, "course_id": course["course_id"]},
            {"_id": 0, "status": 1},
        ))
        total = len(records)
        present = sum(record.get("status", "").lower() == "present" for record in records)
        course["attendance_percentage"] = round(present * 100 / total, 2) if total else 0
    return jsonify({"courses": courses}), 200


@student_bp.route("/my-teachers", methods=["GET"])
@jwt_required()
@role_required("Student")
def my_teachers():
    student_id = get_jwt_identity()
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import TeacherAssignment, User

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        courses = _relational_student_courses(student)
        course_ids = {course.id for course in courses}
        assignments = TeacherAssignment.query.filter(
            TeacherAssignment.organization_id == student.organization_id,
            TeacherAssignment.course_id.in_(course_ids),
        ).all() if course_ids else []
        teachers = []
        seen = set()
        for assignment in assignments:
            if assignment.teacher_id in seen:
                continue
            teacher = db.session.get(User, assignment.teacher_id)
            course = next(
                (item for item in courses if item.id == assignment.course_id),
                None,
            )
            if teacher and teacher.is_active:
                teachers.append(
                    {
                        "teacher_id": teacher.public_id or str(teacher.id),
                        "full_name": teacher.full_name,
                        "course_id": course.code if course else None,
                        "course_name": course.name if course else "",
                    }
                )
                seen.add(assignment.teacher_id)
        return jsonify(teachers), 200
    user = mongo.db.users.find_one({"user_id": student_id}, {"_id": 0})
    if not user:
        return jsonify({"error": "Student not found"}), 404

    course_ids = get_student_course_ids(user)
    assignments = mongo.db.teacher_assignments.find(
        {
            "course_id": {"$in": course_ids},
            "department_key": user.get("department_key"),
        },
        {"_id": 0, "teacher_id": 1, "course_id": 1},
    )
    teachers = []
    seen = set()
    for assignment in assignments:
        teacher_id = assignment.get("teacher_id")
        if teacher_id in seen:
            continue
        teacher = mongo.db.users.find_one(
            {"user_id": teacher_id, "role": "Teacher", "department_key": user.get("department_key")},
            {"_id": 0, "user_id": 1, "full_name": 1},
        )
        course = mongo.db.courses.find_one(
            {"course_id": assignment.get("course_id")},
            {"_id": 0, "name": 1},
        )
        if teacher:
            teachers.append({
                "teacher_id": teacher_id,
                "full_name": teacher.get("full_name", ""),
                "course_id": assignment.get("course_id"),
                "course_name": course.get("name", "") if course else "",
            })
            seen.add(teacher_id)
    return jsonify(teachers), 200


# --------------------------
# 2️⃣ View Attendance
# --------------------------
@student_bp.route("/attendance/view", methods=["GET"])
@jwt_required()
@role_required("Student")
def view_attendance():
    student_id = get_jwt_identity()
    student_id = student_id if isinstance(student_id, str) else student_id.get("user_id")
    course_id = request.args.get("course_id")

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from models.relational import AttendanceRecord, Course

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        records = AttendanceRecord.query.filter_by(
            organization_id=student.organization_id,
            student_id=student.id,
        ).order_by(AttendanceRecord.attended_on).all()
        course_codes = {
            course.id: course.code
            for course in _relational_student_courses(student)
        }
        if course_id and course_id not in course_codes.values():
            return jsonify({"error": "Course is not available to this student"}), 403
        serialized = [
            {
                "course_id": course_codes.get(record.course_id),
                "date": record.attended_on.isoformat(),
                "status": record.status,
                "period": record.period,
                "notes": record.notes,
            }
            for record in records
            if not course_id or course_codes.get(record.course_id) == course_id
        ]
        return jsonify({"status": "ok", "records": serialized}), 200

    query = {"student_id": student_id}
    if course_id:
        query["course_id"] = course_id

    records = list(mongo.db.attendance.find(query, {"_id": 0}))
    return jsonify({"status": "ok", "records": records}), 200


@student_bp.route("/attendance", methods=["GET"])
@jwt_required()
@role_required("Student")
def attendance_summary():
    student_id = get_jwt_identity()
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import AttendanceRecord, Course

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        rows = (
            db.session.query(AttendanceRecord, Course)
            .join(
                Course,
                (Course.id == AttendanceRecord.course_id)
                & (Course.organization_id == AttendanceRecord.organization_id),
            )
            .filter(
                AttendanceRecord.organization_id == student.organization_id,
                AttendanceRecord.student_id == student.id,
            )
            .order_by(AttendanceRecord.attended_on)
            .all()
        )
        summary = {"total_classes": len(rows), "present": 0, "absent": 0, "late": 0}
        by_course = {}
        calendar = []
        for record, course in rows:
            status = record.status.lower()
            if status in summary and status != "total_classes":
                summary[status] += 1
            course_summary = by_course.setdefault(
                course.id,
                {
                    "course_name": course.name,
                    "present": 0,
                    "absent": 0,
                    "late": 0,
                    "total_classes": 0,
                },
            )
            course_summary["total_classes"] += 1
            if status in ("present", "absent", "late"):
                course_summary[status] += 1
            calendar.append(
                {"date": record.attended_on.isoformat(), "status": status}
            )
        summary["attendance_percentage"] = (
            round(summary["present"] * 100 / summary["total_classes"], 2)
            if summary["total_classes"]
            else 0
        )
        for course_summary in by_course.values():
            course_summary["percentage"] = (
                round(
                    course_summary["present"] * 100 / course_summary["total_classes"],
                    2,
                )
                if course_summary["total_classes"]
                else 0
            )
        return jsonify(
            {
                **summary,
                "by_course": list(by_course.values()),
                "calendar": calendar,
            }
        ), 200

    records = list(mongo.db.attendance.find(
        {"student_id": student_id},
        {"_id": 0},
    ).sort("date", 1))
    course_ids = list({record.get("course_id") for record in records if record.get("course_id")})
    courses = {
        course["course_id"]: course.get("name", course["course_id"])
        for course in mongo.db.courses.find(
            {"course_id": {"$in": course_ids}},
            {"_id": 0, "course_id": 1, "name": 1},
        )
    }

    summary = {"total_classes": len(records), "present": 0, "absent": 0, "late": 0}
    by_course = {}
    calendar = []
    for record in records:
        status = (record.get("status") or "").lower()
        if status in summary and status != "total_classes":
            summary[status] += 1
        course_id = record.get("course_id")
        course_summary = by_course.setdefault(course_id, {
            "course_name": courses.get(course_id, course_id),
            "present": 0,
            "absent": 0,
            "late": 0,
            "total_classes": 0,
        })
        course_summary["total_classes"] += 1
        if status in ("present", "absent", "late"):
            course_summary[status] += 1
        calendar.append({"date": str(record.get("date", "")), "status": status})

    summary["attendance_percentage"] = (
        round(summary["present"] * 100 / summary["total_classes"], 2)
        if summary["total_classes"] else 0
    )
    for course_summary in by_course.values():
        course_summary["percentage"] = (
            round(course_summary["present"] * 100 / course_summary["total_classes"], 2)
            if course_summary["total_classes"] else 0
        )
    return jsonify({
        **summary,
        "by_course": list(by_course.values()),
        "calendar": calendar,
    }), 200


# --------------------------
# 3️⃣ View Marks / Performance
# --------------------------
@student_bp.route("/marks/view", methods=["GET"])
@student_bp.route("/course-marks/<course_id>", methods=["GET"])
@jwt_required()
@role_required("Student")
def view_marks(course_id=None):
    student_id = get_jwt_identity()
    student_id = student_id if isinstance(student_id, str) else student_id.get("user_id")
    course_id = course_id or request.args.get("course_id")

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import Assessment, Course, Mark

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        courses = _relational_student_courses(student)
        course_by_id = {course.id: course for course in courses}
        selected_course = next(
            (course for course in courses if course.code == course_id),
            None,
        ) if course_id else None
        if course_id and not selected_course:
            return jsonify({"error": "Course is not available to this student"}), 403
        query = (
            db.session.query(Mark, Assessment, Course)
            .join(
                Assessment,
                (Assessment.id == Mark.assessment_id)
                & (Assessment.organization_id == Mark.organization_id),
            )
            .join(
                Course,
                (Course.id == Assessment.course_id)
                & (Course.organization_id == Assessment.organization_id),
            )
            .filter(
                Mark.organization_id == student.organization_id,
                Mark.student_id == student.id,
            )
        )
        if selected_course:
            query = query.filter(Assessment.course_id == selected_course.id)
        rows = query.order_by(Mark.created_at.desc()).all()
        marks = []
        for mark, assessment, course in rows:
            percentage = (
                float(mark.marks_obtained / assessment.total_marks * 100)
                if assessment.total_marks
                else 0
            )
            marks.append(
                {
                    "course_id": course.code,
                    "course_name": course.name,
                    "assessment": assessment.name,
                    "assessment_type": assessment.assessment_type,
                    "marks_obtained": float(mark.marks_obtained),
                    "obtained_marks": float(mark.marks_obtained),
                    "total_marks": float(assessment.total_marks),
                    "percentage": round(percentage, 2),
                    "grade": calculate_grade(percentage),
                    "feedback": mark.feedback,
                    "created_at": mark.created_at.isoformat()
                    if mark.created_at
                    else None,
                }
            )
        return jsonify({"status": "ok", "marks": marks}), 200

    if course_id:
        user = mongo.db.users.find_one({"user_id": student_id}, {"_id": 0})
        if not user or course_id not in get_student_course_ids(user):
            return jsonify({"error": "Course is not available to this student"}), 403

    query = {"student_id": student_id}
    if course_id:
        query["course_id"] = course_id

    records = list(mongo.db.marks.find(query, {"_id": 0}))
    return jsonify({"status": "ok", "marks": records}), 200


@student_bp.route("/marks", methods=["GET"])
@jwt_required()
@role_required("Student")
def marks_summary():
    student_id = get_jwt_identity()
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import Assessment, Course, Mark

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        rows = (
            db.session.query(Mark, Assessment, Course)
            .join(
                Assessment,
                (Assessment.id == Mark.assessment_id)
                & (Assessment.organization_id == Mark.organization_id),
            )
            .join(
                Course,
                (Course.id == Assessment.course_id)
                & (Course.organization_id == Assessment.organization_id),
            )
            .filter(
                Mark.organization_id == student.organization_id,
                Mark.student_id == student.id,
            )
            .order_by(Mark.created_at)
            .all()
        )
        marks = []
        for mark, assessment, course in rows:
            percentage = (
                float(mark.marks_obtained / assessment.total_marks * 100)
                if assessment.total_marks
                else 0
            )
            marks.append(
                {
                    "course_id": course.code,
                    "course_name": course.name,
                    "assessment": assessment.name,
                    "assessment_type": assessment.assessment_type,
                    "obtained_marks": float(mark.marks_obtained),
                    "marks_obtained": float(mark.marks_obtained),
                    "total_marks": float(assessment.total_marks),
                    "percentage": round(percentage, 2),
                }
            )
        percentages = [record["percentage"] for record in marks]
        return jsonify(
            {
                "marks": marks,
                "average_marks": round(
                    sum(percentages) / len(percentages), 2
                )
                if percentages
                else 0,
                "highest_marks": max(percentages, default=0),
                "total_assessments": len(marks),
                "performance_trend": {
                    "labels": [
                        record["assessment_type"] for record in marks
                    ],
                    "values": percentages,
                },
                "gpa_available": False,
            }
        ), 200

    records = list(mongo.db.marks.find({"student_id": student_id}, {"_id": 0}))
    percentages = []
    for record in records:
        value = record.get("percentage")
        if value is None and record.get("total_marks"):
            value = record.get("marks_obtained", record.get("obtained_marks", 0)) * 100 / record["total_marks"]
        if value is not None:
            record["percentage"] = round(float(value), 2)
            percentages.append(record["percentage"])
        record["obtained_marks"] = record.get("marks_obtained", record.get("obtained_marks", 0))
        record["assessment_type"] = record.get("assessment", record.get("assessment_type", "Assessment"))
        course = mongo.db.courses.find_one(
            {"course_id": record.get("course_id")},
            {"_id": 0, "name": 1},
        )
        record["course_name"] = course.get("name", record.get("course_id")) if course else record.get("course_id")

    return jsonify({
        "marks": records,
        "average_marks": round(sum(percentages) / len(percentages), 2) if percentages else 0,
        "highest_marks": max(percentages, default=0),
        "total_assessments": len(records),
        "performance_trend": {
            "labels": [record.get("assessment_type", "Assessment") for record in records],
            "values": [record.get("percentage", 0) for record in records],
        },
        "gpa_available": False,
    }), 200


# --------------------------
# 4️⃣ Profile Update Request
# --------------------------
@student_bp.route("/profile/request-update", methods=["POST"])
@jwt_required()
@role_required("Student")
def request_profile_update():
    student_id = get_jwt_identity()
    student_id = student_id if isinstance(student_id, str) else student_id.get("user_id")
    data = request.get_json() or {}

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import ProfileUpdateRequest

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        updated_fields = data.get("updated_fields")
        allowed_fields = {"full_name", "phone", "address"}
        if not isinstance(updated_fields, dict):
            return jsonify({"error": "updated_fields must be an object"}), 422
        changes = {
            key: value.strip()
            for key, value in updated_fields.items()
            if key in allowed_fields
            and isinstance(value, str)
            and value.strip()
        }
        if not changes:
            return jsonify({"error": "Provide at least one valid profile field"}), 422
        profile_request = ProfileUpdateRequest(
            organization_id=student.organization_id,
            student_id=student.id,
            requested_changes=changes,
            status="pending",
        )
        try:
            db.session.add(profile_request)
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception(
                "PostgreSQL profile update request could not be created"
            )
            return jsonify({"error": "Profile update request could not be created"}), 500
        return jsonify(
            {
                "status": "ok",
                "message": "Profile update request submitted",
                "request_id": str(profile_request.id),
            }
        ), 201

    student = mongo.db.users.find_one(
        {"user_id": student_id}, {"_id": 0, "department_key": 1}
    )
    if not student:
        return jsonify({"error": "Student not found"}), 404

    updated_fields = data.get("updated_fields")
    allowed_fields = {"full_name", "phone", "address"}
    if not isinstance(updated_fields, dict):
        return jsonify({"error": "updated_fields must be an object"}), 422
    changes = {
        key: str(value).strip()
        for key, value in updated_fields.items()
        if key in allowed_fields and isinstance(value, str) and value.strip()
    }
    if not changes:
        return jsonify({"error": "Provide at least one valid profile field"}), 422

    request_id = str(uuid4())
    mongo.db.update_requests.insert_one({
        "request_id": request_id,
        "requester_id": student_id,
        "department_key": student.get("department_key"),
        "type": "profile_update",
        "changes": changes,
        "reason": (data.get("reason") or "").strip()[:500]
        if isinstance(data.get("reason", ""), str) else "",
        "status": "Pending",
        "requested_at": datetime.utcnow(),
    })

    return jsonify({
        "status": "ok",
        "message": "Profile update request submitted",
        "request_id": request_id,
    }), 201


@student_bp.route("/profile/update-requests", methods=["GET"])
@jwt_required()
@role_required("Student")
def get_profile_update_requests():
    student_id = get_jwt_identity()
    student_id = student_id if isinstance(student_id, str) else student_id.get("user_id")
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from models.relational import ProfileUpdateRequest

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        requests = ProfileUpdateRequest.query.filter_by(
            organization_id=student.organization_id,
            student_id=student.id,
        ).order_by(ProfileUpdateRequest.created_at.desc()).all()
        return jsonify(
            {
                "requests": [
                    {
                        "request_id": str(item.id),
                        "changes": item.requested_changes,
                        "status": item.status.capitalize(),
                        "requested_at": item.created_at.isoformat()
                        if item.created_at
                        else None,
                        "approved_at": item.reviewed_at.isoformat()
                        if item.status == "approved" and item.reviewed_at
                        else None,
                        "rejected_at": item.reviewed_at.isoformat()
                        if item.status == "rejected" and item.reviewed_at
                        else None,
                        "rejected_reason": item.review_notes
                        if item.status == "rejected"
                        else None,
                    }
                    for item in requests
                ]
            }
        ), 200
    requests = list(
        mongo.db.update_requests.find(
            {"requester_id": student_id},
            {"_id": 0, "request_id": 1, "changes": 1, "status": 1,
             "requested_at": 1, "approved_at": 1, "rejected_at": 1,
             "rejected_reason": 1},
        ).sort("requested_at", -1)
    )
    return jsonify({"requests": requests}), 200


# --------------------------
# 5️⃣ Doubts / Messages
# --------------------------
@student_bp.route("/messages", methods=["POST"])
@jwt_required()
@role_required("Student")
def send_message():
    student_id = get_jwt_identity()
    student_id = student_id if isinstance(student_id, str) else student_id.get("user_id")
    data = request.get_json() or {}

    teacher_id = data.get("teacher_id")
    message = data.get("message") or data.get("content")
    subject = data.get("subject") or ""
    if not isinstance(teacher_id, str) or not isinstance(message, str) or not message.strip():
        return jsonify({"error": "teacher_id and message are required"}), 422
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import DirectMessage, TeacherAssignment, User

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        teacher = User.query.filter_by(
            organization_id=student.organization_id,
            public_id=teacher_id,
            role="Teacher",
            is_active=True,
        ).first()
        course_ids = {course.id for course in _relational_student_courses(student)}
        assignment = (
            TeacherAssignment.query.filter(
                TeacherAssignment.organization_id == student.organization_id,
                TeacherAssignment.teacher_id == teacher.id,
                TeacherAssignment.course_id.in_(course_ids),
            ).first()
            if teacher and course_ids
            else None
        )
        if not assignment:
            return jsonify(
                {"error": "Teacher is not assigned to one of your courses"}
            ), 403
        direct_message = DirectMessage(
            organization_id=student.organization_id,
            sender_id=student.id,
            receiver_id=teacher.id,
            subject=subject.strip()[:160],
            content=message.strip()[:5000],
        )
        try:
            db.session.add(direct_message)
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL student message could not be sent")
            return jsonify({"error": "Message could not be sent"}), 500
        return jsonify(
            {
                "status": "ok",
                "message": "Message sent",
                "message_id": str(direct_message.id),
            }
        ), 201

    user = mongo.db.users.find_one({"user_id": student_id}, {"_id": 0})
    if not user:
        return jsonify({"error": "Student not found"}), 404
    course_ids = get_student_course_ids(user)
    assignment = mongo.db.teacher_assignments.find_one({
        "teacher_id": teacher_id,
        "course_id": {"$in": course_ids},
        "department_key": user.get("department_key"),
    })
    if not assignment:
        return jsonify({"error": "Teacher is not assigned to one of your courses"}), 403

    message_id = str(uuid4())
    mongo.db.messages.insert_one({
        "message_id": message_id,
        "sender_id": student_id,
        "receiver_id": teacher_id,
        "course_id": assignment.get("course_id"),
        "subject": subject.strip()[:160],
        "message": message.strip()[:5000],
        "role": "student",
        "timestamp": datetime.utcnow(),
        "status": "unread",
    })
    return jsonify({"status": "ok", "message": "Message sent", "message_id": message_id}), 201


@student_bp.route("/messages", methods=["GET"])
@jwt_required()
@role_required("Student")
def get_messages():
    student_id = get_jwt_identity()
    student_id = student_id if isinstance(student_id, str) else student_id.get("user_id")

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from models.relational import DirectMessage

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        messages = DirectMessage.query.filter(
            DirectMessage.organization_id == student.organization_id,
            (DirectMessage.sender_id == student.id)
            | (DirectMessage.receiver_id == student.id),
        ).order_by(DirectMessage.created_at.desc()).all()
        return jsonify(
            {
                "status": "ok",
                "messages": [
                    _serialize_relational_student_message(item, student.id)
                    for item in messages
                ],
            }
        ), 200

    msgs = list(mongo.db.messages.find(
        {"$or": [{"sender_id": student_id}, {"receiver_id": student_id}]},
        {"_id": 0},
    ).sort("timestamp", -1))
    return jsonify({"status": "ok", "messages": msgs}), 200


@student_bp.route("/messages/inbox", methods=["GET"])
@jwt_required()
@role_required("Student")
def student_message_inbox():
    student_id = get_jwt_identity()
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from models.relational import DirectMessage

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        messages = DirectMessage.query.filter_by(
            organization_id=student.organization_id,
            receiver_id=student.id,
        ).order_by(DirectMessage.created_at.desc()).all()
        return jsonify(
            [
                _serialize_relational_student_message(item, student.id)
                for item in messages
            ]
        ), 200
    messages = list(mongo.db.messages.find(
        {"receiver_id": student_id, "sender_id": {"$exists": True}},
        {"_id": 0},
    ).sort("timestamp", -1))
    return jsonify([serialize_student_message(message, student_id) for message in messages]), 200


@student_bp.route("/messages/sent", methods=["GET"])
@jwt_required()
@role_required("Student")
def student_sent_messages():
    student_id = get_jwt_identity()
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from models.relational import DirectMessage

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        messages = DirectMessage.query.filter_by(
            organization_id=student.organization_id,
            sender_id=student.id,
        ).order_by(DirectMessage.created_at.desc()).all()
        return jsonify(
            [
                _serialize_relational_student_message(item, student.id)
                for item in messages
            ]
        ), 200
    messages = list(mongo.db.messages.find(
        {"sender_id": student_id, "receiver_id": {"$exists": True}},
        {"_id": 0},
    ).sort("timestamp", -1))
    return jsonify([serialize_student_message(message, student_id) for message in messages]), 200


@student_bp.route("/messages/<message_id>", methods=["GET"])
@jwt_required()
@role_required("Student")
def student_message_detail(message_id):
    student_id = get_jwt_identity()
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from uuid import UUID
        from extensions import db
        from models.relational import DirectMessage

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        try:
            message_uuid = UUID(str(message_id))
        except ValueError:
            return jsonify({"error": "Message not found"}), 404
        message = DirectMessage.query.filter(
            DirectMessage.id == message_uuid,
            DirectMessage.organization_id == student.organization_id,
            (DirectMessage.sender_id == student.id)
            | (DirectMessage.receiver_id == student.id),
        ).first()
        if not message:
            return jsonify({"error": "Message not found"}), 404
        if message.receiver_id == student.id and not message.read_at:
            message.read_at = datetime.utcnow()
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()
                current_app.logger.exception(
                    "PostgreSQL student message could not be marked read"
                )
                return jsonify({"error": "Message could not be opened"}), 500
        return jsonify(
            _serialize_relational_student_message(message, student.id)
        ), 200
    message = mongo.db.messages.find_one(
        {
            "message_id": message_id,
            "$or": [{"sender_id": student_id}, {"receiver_id": student_id}],
        },
        {"_id": 0},
    )
    if not message:
        return jsonify({"error": "Message not found"}), 404
    if message.get("receiver_id") == student_id:
        mongo.db.messages.update_one(
            {"message_id": message_id},
            {"$set": {"status": "read", "read_at": datetime.utcnow()}},
        )
        message["status"] = "read"
    return jsonify(serialize_student_message(message, student_id)), 200


# --------------------------
# 6️⃣ Download Performance Report (PDF)
# --------------------------
@student_bp.route("/report/download", methods=["GET"])
@jwt_required()
@role_required("Student")
def download_report():
    student_id = get_jwt_identity()
    student_id = student_id if isinstance(student_id, str) else student_id.get("user_id")

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import (
            Assessment,
            AttendanceRecord,
            Course,
            Mark,
            OrganizationalUnit,
        )

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        department = (
            db.session.get(OrganizationalUnit, student.department_id)
            if student.department_id
            else None
        )
        rows = (
            db.session.query(Mark, Assessment, Course)
            .join(
                Assessment,
                (Assessment.id == Mark.assessment_id)
                & (Assessment.organization_id == Mark.organization_id),
            )
            .join(
                Course,
                (Course.id == Assessment.course_id)
                & (Course.organization_id == Assessment.organization_id),
            )
            .filter(
                Mark.organization_id == student.organization_id,
                Mark.student_id == student.id,
            )
            .order_by(Mark.created_at)
            .all()
        )
        attendance = AttendanceRecord.query.filter_by(
            organization_id=student.organization_id,
            student_id=student.id,
        ).all()
        attendance_by_course = {}
        for record in attendance:
            summary = attendance_by_course.setdefault(record.course_id, [0, 0])
            summary[1] += 1
            summary[0] += record.status.lower() == "present"
        buffer = BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=A4)
        width, height = A4
        y = height - inch
        pdf.setFont("Helvetica-Bold", 14)
        pdf.drawString(inch, y, f"Performance Report - {student.full_name}")
        y -= 0.3 * inch
        pdf.setFont("Helvetica", 11)
        pdf.drawString(inch, y, f"Student ID: {student.public_id or student.id}")
        y -= 0.2 * inch
        pdf.drawString(
            inch,
            y,
            f"Department: {department.name if department else 'N/A'}",
        )
        y -= 0.4 * inch
        pdf.setFont("Helvetica-Bold", 12)
        pdf.drawString(inch, y, "Course / Assessment")
        pdf.drawString(3.5 * inch, y, "Marks % / Grade")
        pdf.drawString(5.5 * inch, y, "Attendance %")
        y -= 0.25 * inch
        pdf.setFont("Helvetica", 11)
        for mark, assessment, course in rows:
            percentage = (
                float(mark.marks_obtained / assessment.total_marks * 100)
                if assessment.total_marks
                else 0
            )
            total, present = attendance_by_course.get(course.id, [0, 0])
            attendance_percentage = (
                round(present * 100 / total, 2) if total else "N/A"
            )
            pdf.drawString(
                inch,
                y,
                f"{course.name} / {assessment.name}",
            )
            pdf.drawString(
                3.5 * inch,
                y,
                f"{percentage:.2f}% / {calculate_grade(percentage)}",
            )
            pdf.drawString(5.5 * inch, y, str(attendance_percentage))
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
            download_name=f"report_{student.public_id or student.id}.pdf",
            mimetype="application/pdf",
        )

    user = mongo.db.users.find_one({"user_id": student_id}, {"_id": 0})
    if not user:
        return jsonify({"error": "Student not found"}), 404
    marks = list(mongo.db.marks.find({"student_id": student_id}, {"_id": 0}))
    attendance = list(mongo.db.attendance.find({"student_id": student_id}, {"_id": 0}))

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    y = height - inch

    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(inch, y, f"Performance Report - {user.get('full_name', 'Student')}")
    y -= 0.3 * inch
    pdf.setFont("Helvetica", 11)
    pdf.drawString(inch, y, f"Student ID: {student_id}")
    y -= 0.2 * inch
    department = mongo.db.departments.find_one(
        {"department_key": user.get("department_key")},
        {"_id": 0, "name": 1},
    )
    pdf.drawString(
        inch,
        y,
        f"Department: {department.get('name') if department else user.get('department_key', 'N/A')}",
    )
    y -= 0.4 * inch

    pdf.setFont("Helvetica-Bold", 12)
    pdf.drawString(inch, y, "Course / Assessment")
    pdf.drawString(3.5 * inch, y, "Marks % / Grade")
    pdf.drawString(5.5 * inch, y, "Attendance %")
    y -= 0.25 * inch
    pdf.setFont("Helvetica", 11)

    # Aggregate
    for m in marks:
        course_id = m.get("course_id", "Unknown course")
        att_match = [a for a in attendance if a.get("course_id") == course_id]
        att_percent = "N/A"
        if att_match:
            total = len(att_match)
            present = len([a for a in att_match if a["status"] == "Present"])
            att_percent = round((present / total) * 100, 2)
        course = mongo.db.courses.find_one(
            {"course_id": course_id},
            {"_id": 0, "name": 1},
        )
        percent = m.get("percentage")
        if percent is None and m.get("total_marks"):
            percent = (
                m.get("marks_obtained", m.get("obtained_marks", 0))
                / m["total_marks"]
            ) * 100
        percent = round(float(percent or 0), 2)
        assessment = m.get("assessment", m.get("assessment_type", "Assessment"))
        pdf.drawString(
            inch,
            y,
            f"{course.get('name') if course else course_id} / {assessment}",
        )
        pdf.drawString(3.5 * inch, y, f"{percent}% / {calculate_grade(percent)}")
        pdf.drawString(5.5 * inch, y, str(att_percent))
        y -= 0.25 * inch
        if y < inch:
            pdf.showPage()
            y = height - inch
            pdf.setFont("Helvetica", 11)

    pdf.save()
    buffer.seek(0)
    filename = f"report_{student_id}.pdf"
    return send_file(buffer, as_attachment=True, download_name=filename, mimetype="application/pdf")


# --------------------------
# 7️⃣ Get Resources for Course
# --------------------------
@student_bp.route("/resources/<course_id>", methods=["GET"])
@student_bp.route("/course-materials/<course_id>", methods=["GET"])
@jwt_required()
@role_required("Student")
def get_course_resources(course_id):
    """Get all resources available for a course"""
    student_id = get_jwt_identity()
    student_id = student_id if isinstance(student_id, str) else student_id.get("user_id")

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from models.relational import LearningResource

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        course = next(
            (
                item
                for item in _relational_student_courses(student)
                if item.code == course_id
            ),
            None,
        )
        if not course:
            return jsonify({"error": "Not enrolled in this course"}), 403
        resources = LearningResource.query.filter_by(
            organization_id=student.organization_id,
            course_id=course.id,
            is_active=True,
        ).order_by(LearningResource.created_at.desc()).all()
        return jsonify(
            {
                "status": "ok",
                "resources": [
                    {
                        "file_id": str(resource.id),
                        "title": resource.title,
                        "resource_type": resource.resource_type,
                        "related_id": course.code,
                        "uploaded_by": str(resource.uploaded_by_id),
                        "uploaded_at": resource.created_at.isoformat()
                        if resource.created_at
                        else None,
                        "video_url": resource.external_url,
                        **(resource.metadata_json or {}),
                    }
                    for resource in resources
                ],
            }
        ), 200

    # Verify student is enrolled in the course
    user = mongo.db.users.find_one({"user_id": student_id}, {"_id": 0})
    if not user or course_id not in get_student_course_ids(user):
        return jsonify({"error": "Not enrolled in this course"}), 403

    # Get resources for the course
    resources = list(mongo.db.resources.find(
        {"related_id": course_id, "is_active": True},
        {"_id": 0, "file_path": 0}
    ).sort("uploaded_at", -1))

    return jsonify({"status": "ok", "resources": resources}), 200


@student_bp.route("/download-material/<file_id>", methods=["GET"])
@jwt_required()
@role_required("Student")
def download_course_resource(file_id):
    student_id = get_jwt_identity()
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        import os
        from uuid import UUID
        from extensions import db
        from models.relational import LearningResource

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        try:
            resource_id = UUID(str(file_id))
        except ValueError:
            return jsonify({"error": "Resource not found or unavailable"}), 404
        enrolled_course_ids = {
            course.id for course in _relational_student_courses(student)
        }
        resource = LearningResource.query.filter(
            LearningResource.id == resource_id,
            LearningResource.organization_id == student.organization_id,
            LearningResource.course_id.in_(enrolled_course_ids),
            LearningResource.is_active.is_(True),
        ).first() if enrolled_course_ids else None
        if not resource or not resource.storage_key:
            return jsonify({"error": "Resource file is unavailable"}), 404
        resource_root = os.path.realpath(
            os.path.join(
                os.path.dirname(os.path.dirname(__file__)),
                "uploads",
                "resources",
            )
        )
        file_path = os.path.realpath(
            os.path.join(resource_root, resource.storage_key)
        )
        if (
            os.path.commonpath([resource_root, file_path]) != resource_root
            or not os.path.isfile(file_path)
        ):
            return jsonify({"error": "Resource file is unavailable"}), 404
        metadata = dict(resource.metadata_json or {})
        metadata["download_count"] = int(metadata.get("download_count", 0)) + 1
        resource.metadata_json = metadata
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception(
                "PostgreSQL resource download count could not be updated"
            )
            return jsonify({"error": "Resource could not be downloaded"}), 500
        return send_file(
            file_path,
            as_attachment=True,
            download_name=metadata.get("original_filename") or "course-resource",
        )
    user = mongo.db.users.find_one({"user_id": student_id}, {"_id": 0})
    if not user:
        return jsonify({"error": "Student not found"}), 404

    course_ids = get_student_course_ids(user)
    resource = mongo.db.resources.find_one({
        "file_id": file_id,
        "related_id": {"$in": course_ids},
        "is_active": True,
    })
    if not resource:
        return jsonify({"error": "Resource not found or unavailable"}), 404

    import os
    resource_root = os.path.realpath(
        os.path.join(os.path.dirname(os.path.dirname(__file__)), "uploads", "resources")
    )
    file_path = os.path.realpath(resource.get("file_path", ""))
    if os.path.commonpath([resource_root, file_path]) != resource_root or not os.path.isfile(file_path):
        return jsonify({"error": "Resource file is unavailable"}), 404

    mongo.db.resources.update_one(
        {"file_id": file_id},
        {"$inc": {"download_count": 1}},
    )
    return send_file(
        file_path,
        as_attachment=True,
        download_name=resource.get("original_filename") or "course-resource",
    )


# --------------------------
# 8️⃣ Get Announcements
# --------------------------
@student_bp.route("/announcements", methods=["GET"])
@jwt_required()
@role_required("Student")
def get_student_announcements():
    """Get all announcements for student's enrolled courses"""
    student_id = get_jwt_identity()
    student_id = student_id if isinstance(student_id, str) else student_id.get("user_id")

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import Announcement, Course, User

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        course_ids = [
            course.id for course in _relational_student_courses(student)
        ]
        rows = (
            db.session.query(Announcement, Course, User)
            .join(
                Course,
                (Course.id == Announcement.course_id)
                & (Course.organization_id == Announcement.organization_id),
            )
            .join(
                User,
                (User.id == Announcement.created_by_id)
                & (User.organization_id == Announcement.organization_id),
            )
            .filter(
                Announcement.organization_id == student.organization_id,
                Announcement.course_id.in_(course_ids),
                Announcement.is_active.is_(True),
            )
            .order_by(
                Announcement.published_at.desc().nullslast(),
                Announcement.created_at.desc(),
            )
            .all()
            if course_ids
            else []
        )
        return jsonify(
            {
                "status": "ok",
                "announcements": [
                    {
                        "announcement_id": str(announcement.id),
                        "course_id": course.code,
                        "course_name": course.name,
                        "teacher_name": teacher.full_name,
                        "title": announcement.title,
                        "content": announcement.content,
                        "priority": announcement.priority,
                        "created_at": (
                            announcement.published_at or announcement.created_at
                        ).isoformat(),
                        "is_active": announcement.is_active,
                    }
                    for announcement, course, teacher in rows
                ],
            }
        ), 200

    # Get student's enrolled courses
    user = mongo.db.users.find_one({"user_id": student_id}, {"_id": 0})
    if not user:
        return jsonify({"error": "Student not found"}), 404
    enrolled_courses = get_student_course_ids(user)

    # Get announcements for enrolled courses
    announcements = list(mongo.db.announcements.find(
        {"course_id": {"$in": enrolled_courses}, "is_active": True},
        {"_id": 0}
    ).sort("created_at", -1))

    # Add course and teacher info
    for announcement in announcements:
        course = mongo.db.courses.find_one(
            {"course_id": announcement.get("course_id")},
            {"_id": 0, "course_name": 1}
        )
        teacher = mongo.db.users.find_one(
            {"user_id": announcement.get("created_by")},
            {"_id": 0, "full_name": 1}
        )
        announcement["course_name"] = course.get("course_name", "N/A") if course else "N/A"
        announcement["teacher_name"] = teacher.get("full_name", "N/A") if teacher else "N/A"

    return jsonify({"status": "ok", "announcements": announcements}), 200


# --------------------------
# 9️⃣ Get Performance Analytics
# --------------------------
@student_bp.route("/analytics/performance", methods=["GET"])
@jwt_required()
@role_required("Student")
def get_performance_analytics():
    """Get detailed performance analytics for student"""
    from models.marks_model import get_student_performance_analysis

    student_id = get_jwt_identity()
    student_id = student_id if isinstance(student_id, str) else student_id.get("user_id")

    course_id = request.args.get("course_id")

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import Assessment, Course, Mark

        student = _relational_student()
        if not student:
            return jsonify({"error": "Student not found"}), 404
        courses = _relational_student_courses(student)
        selected_course = next(
            (course for course in courses if course.code == course_id),
            None,
        ) if course_id else None
        if course_id and not selected_course:
            return jsonify({"error": "Course is not available to this student"}), 403
        query = (
            db.session.query(Mark, Assessment, Course)
            .join(
                Assessment,
                (Assessment.id == Mark.assessment_id)
                & (Assessment.organization_id == Mark.organization_id),
            )
            .join(
                Course,
                (Course.id == Assessment.course_id)
                & (Course.organization_id == Assessment.organization_id),
            )
            .filter(
                Mark.organization_id == student.organization_id,
                Mark.student_id == student.id,
            )
        )
        if selected_course:
            query = query.filter(Assessment.course_id == selected_course.id)
        records = [
            {
                "assessment": assessment.assessment_type,
                "percentage": float(mark.marks_obtained / assessment.total_marks * 100)
                if assessment.total_marks
                else 0,
                "date": mark.created_at.isoformat() if mark.created_at else "",
                "course_id": course.code,
                "assessment_name": assessment.name,
            }
            for mark, assessment, course in query.order_by(Mark.created_at).all()
        ]
        analysis = get_student_performance_analysis(records)
        return jsonify(
            {"status": "ok", "performance_analysis": analysis}
        ), 200

    # Build query
    query = {"student_id": student_id}
    if course_id:
        query["course_id"] = course_id

    # Get marks records
    marks_records = list(mongo.db.marks.find(query, {"_id": 0}))

    # Analyze performance
    analysis = get_student_performance_analysis(marks_records)

    return jsonify({"status": "ok", "performance_analysis": analysis}), 200


# --------------------------
# 🔟 Upload Profile Picture
# --------------------------
@student_bp.route("/profile/upload-picture", methods=["POST"])
@jwt_required()
@role_required("Student")
def upload_profile_picture():
    """Upload profile picture"""
    from utils.file_handler import validate_file_upload, create_file_record, organize_by_date
    import os

    student_id = get_jwt_identity()
    student_id = student_id if isinstance(student_id, str) else student_id.get("user_id")

    # Check if file is present
    if 'file' not in request.files:
        return jsonify({"error": "No file provided"}), 400

    file = request.files['file']

    # Validate file (only images)
    is_valid, error_msg = validate_file_upload(file, ['image'])
    if not is_valid:
        return jsonify({"error": error_msg}), 400

    # Create upload folder
    upload_folder = os.path.join(current_app.config["UPLOAD_FOLDER"], "profiles")
    os.makedirs(upload_folder, exist_ok=True)

    # Create file record
    file_record = create_file_record(file, student_id, 'profile_picture', student_id, 'Profile Picture')

    # Save file
    try:
        file_path = organize_by_date(upload_folder, file_record['unique_filename'])
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        file.save(file_path)
    except Exception as e:
        return jsonify({"error": f"File save failed: {str(e)}"}), 500

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from extensions import db
        from models.relational import User

        user = db.session.get(User, getattr(g, "user_id", None))
        if not user or user.role != "Student":
            os.remove(file_path)
            return jsonify({"error": "Student not found"}), 404
        profile = dict(user.profile or {})
        profile.update(
            {
                "profile_picture": file_record["unique_filename"],
                "profile_picture_url": (
                    f"/uploads/profiles/{file_record['unique_filename']}"
                ),
            }
        )
        user.profile = profile
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            try:
                os.remove(file_path)
            except OSError:
                current_app.logger.exception(
                    "Uploaded profile picture could not be removed after database failure"
                )
            current_app.logger.exception(
                "PostgreSQL student profile picture update failed"
            )
            return jsonify({"error": "Profile picture could not be saved"}), 500
        return jsonify(
            {
                "status": "ok",
                "message": "Profile picture uploaded successfully",
                "data": {
                    "filename": file_record["unique_filename"],
                    "url": f"/uploads/profiles/{file_record['unique_filename']}",
                },
            }
        ), 200

    # Update user profile
    mongo.db.users.update_one(
        {"user_id": student_id},
        {"$set": {
            "profile_picture": file_record['unique_filename'],
            "profile_picture_url": f"/uploads/profiles/{file_record['unique_filename']}",
            "updated_at": datetime.utcnow()
        }}
    )

    return jsonify({
        "status": "ok",
        "message": "Profile picture uploaded successfully",
        "data": {
            "filename": file_record['unique_filename'],
            "url": f"/uploads/profiles/{file_record['unique_filename']}"
        }
    }), 200
