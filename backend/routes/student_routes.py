from flask import Blueprint, jsonify, request, send_file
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


@student_bp.route("/profile", methods=["GET"])
@jwt_required()
@role_required("Student")
def student_profile():
    student_id = get_jwt_identity()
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
    upload_folder = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'uploads', 'profiles')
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
