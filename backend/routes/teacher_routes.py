from flask import Blueprint, jsonify, request, send_file
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime, timedelta
from bson import ObjectId
from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import inch
<<<<<<< HEAD
from extensions import limiter, mongo
=======
from extensions import mongo, limiter
>>>>>>> d37af55a6e65b90a7120bd3bd0d783082491f8f2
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

teacher_bp = Blueprint("teacher_bp", __name__)

# File upload configuration
UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'uploads', 'resources')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# --------------------------
# Helper Functions
# --------------------------

def is_teacher_assigned(teacher_id, course_id):
    """Check if teacher is assigned to a particular course"""
    return mongo.db.teacher_assignments.count_documents({
        "teacher_id": teacher_id,
        "course_id": course_id
    }) > 0


def get_teacher_courses(teacher_id):
    """Get all course IDs assigned to the teacher"""
    assignments = list(
        mongo.db.teacher_assignments.find({"teacher_id": teacher_id}, {"_id": 0, "course_id": 1})
    )
    return [a["course_id"] for a in assignments]


def _teacher_course_students(course_id):
    course = mongo.db.courses.find_one({"course_id": course_id}, {"_id": 0})
    if not course:
        return []

    department_key = course.get("department_key")
    if not department_key:
        return []
    students = mongo.db.users.find(
        {"role": "Student", "department_key": department_key},
        {"_id": 0, "user_id": 1, "full_name": 1, "email": 1, "roll_number": 1,
         "enrolled_courses": 1, "year_sem_id": 1},
    )
    result = []
    for student in students:
        enrolled = student.get("enrolled_courses")
        if enrolled is not None:
            is_enrolled = course_id in enrolled
        else:
            period_id = student.get("year_sem_id")
            period = None
            if period_id:
                period = mongo.db.years_sems.find_one({"_id": period_id}, {"_id": 0, "name": 1})
                if not period and ObjectId.is_valid(str(period_id)):
                    period = mongo.db.years_sems.find_one(
                        {"_id": ObjectId(str(period_id))}, {"_id": 0, "name": 1}
                    )
            course_period = course.get("year_sem_name")
            is_enrolled = bool(
                course_period
                and period
                and period.get("name") == course_period
            )
        if is_enrolled:
            result.append(student)
    return result


def _is_student_enrolled_in_course(student_id, course_id):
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

    course_ids = get_teacher_courses(teacher_id)
    courses = list(mongo.db.courses.find({"course_id": {"$in": course_ids}}, {"_id": 0}))

    students_by_id = {}
    for course_id in course_ids:
        for student in _teacher_course_students(course_id):
            students_by_id[student["user_id"]] = student

    pending_reqs = mongo.db.update_requests.count_documents(
        {"status": "Pending", "teacher_id": teacher_id}
    )

    attendance = list(mongo.db.attendance.find({"teacher_id": teacher_id}, {"_id": 0}))
    present_count = sum(
        str(record.get("status", "")).lower() == "present" for record in attendance
    )
    attendance_rate = round(present_count / len(attendance) * 100, 2) if attendance else 0
    today = datetime.utcnow().strftime("%Y-%m-%d")
    classes_today = len({
        (record.get("course_id"), record.get("date"), record.get("period"))
        for record in attendance if record.get("date") == today
    })

    start_date = (datetime.utcnow().date() - timedelta(days=27))
    attendance_by_week = {}
    marks_ranges = {"0-40": 0, "41-60": 0, "61-80": 0, "81-100": 0}
    for record in attendance:
        try:
            day = datetime.strptime(record.get("date", ""), "%Y-%m-%d").date()
            offset = (day - start_date).days
            if 0 <= offset < 28:
                bucket = offset // 7
                totals = attendance_by_week.setdefault(bucket, {"present": 0, "total": 0})
                totals["total"] += 1
                if str(record.get("status", "")).lower() == "present":
                    totals["present"] += 1
        except (TypeError, ValueError):
            continue
    marks = list(mongo.db.marks.find({"teacher_id": teacher_id}, {"_id": 0, "percentage": 1}))
    for record in marks:
        percentage = float(record.get("percentage", 0) or 0)
        bucket = "0-40" if percentage <= 40 else "41-60" if percentage <= 60 else "61-80" if percentage <= 80 else "81-100"
        marks_ranges[bucket] += 1
    course_names = {
        course.get("course_id"): course.get("name", course.get("course_name", ""))
        for course in courses
    }
    recent_records = []
    for record in mongo.db.attendance.find({"teacher_id": teacher_id}).sort("timestamp", -1).limit(10):
        recent_records.append({
            "activity": "Attendance recorded",
            "course_name": course_names.get(record.get("course_id"), record.get("course_id", "")),
            "date": record.get("date"),
            "status": record.get("status", "completed"),
            "timestamp": record.get("timestamp"),
        })
    for record in mongo.db.marks.find({"teacher_id": teacher_id}).sort("timestamp", -1).limit(10):
        recent_records.append({
            "activity": "Marks recorded",
            "course_name": course_names.get(record.get("course_id"), record.get("course_id", "")),
            "date": record.get("date"),
            "status": "completed",
            "timestamp": record.get("timestamp"),
        })
    recent_records.sort(key=lambda item: str(item.get("timestamp") or ""), reverse=True)

    return jsonify({
        "status": "ok",
        "dashboard": {
            "teacher_id": teacher_id,
            "total_courses": len(courses),
            "total_students": len(students_by_id),
            "pending_requests": pending_reqs,
            "classes_today": classes_today,
            "attendance_rate": attendance_rate,
            "attendance_trend": {
                "labels": [
                    (start_date + timedelta(days=index * 7)).strftime("%b %d")
                    for index in range(4)
                ],
                "values": [
                    round(
                        attendance_by_week[index]["present"]
                        / attendance_by_week[index]["total"] * 100,
                        2,
                    ) if attendance_by_week.get(index, {}).get("total") else 0
                    for index in range(4)
                ],
            },
            "marks_distribution": {
                "labels": list(marks_ranges),
                "values": list(marks_ranges.values()),
            },
            "courses": courses,
            "recent_logs": recent_records[:10],
        }
    }), 200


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

    if not is_teacher_assigned(teacher_id, data["course_id"]):
        return jsonify({"error": "Unauthorized: You are not assigned to this course"}), 403
    if not _is_student_enrolled_in_course(data["student_id"], data["course_id"]):
        return jsonify({"error": "Student is not enrolled in this course"}), 403
    valid, validation_error = validate_attendance_data(data)
    if not valid:
        return jsonify({"error": validation_error}), 400

    record = {
        "teacher_id": teacher_id,
        "course_id": data["course_id"],
        "student_id": data["student_id"],
        "date": data["date"],
        "period": int(data["period"]),
        "status": data["status"],
        "remark": data.get("remark", ""),
        "timestamp": datetime.utcnow()
    }

    mongo.db.attendance.insert_one(record)

    mongo.db.logs.insert_one({
        "action": f"Marked attendance for {data['student_id']} ({data['status']})",
        "by": teacher_id,
        "timestamp": datetime.utcnow()
    })

    return jsonify({"status": "ok", "message": "Attendance marked successfully"}), 201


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
    if not ObjectId.is_valid(str(data["attendance_id"])):
        return jsonify({"error": "Invalid attendance_id"}), 400

    record = mongo.db.attendance.find_one({"_id": ObjectId(data["attendance_id"])})
    if not record or record["teacher_id"] != teacher_id:
        return jsonify({"error": "Record not found or unauthorized"}), 404
    valid, validation_error = validate_attendance_data({
        **record,
        "status": data["status"],
        "period": record.get("period", 1),
        "date": record.get("date"),
    })
    if not valid:
        return jsonify({"error": validation_error}), 400

    mongo.db.attendance.update_one(
        {"_id": ObjectId(data["attendance_id"])},
        {"$set": {
            "status": data["status"],
            "remark": data.get("remark", ""),
            "updated_at": datetime.utcnow()
        }}
    )

    mongo.db.logs.insert_one({
        "action": f"Updated attendance ({data['attendance_id']}) → {data['status']}",
        "by": teacher_id,
        "timestamp": datetime.utcnow()
    })

    return jsonify({"status": "ok", "message": "Attendance updated"}), 200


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

    if course_id and not is_teacher_assigned(teacher_id, course_id):
        return jsonify({"error": "Unauthorized: Not assigned to this course"}), 403

    query = {"teacher_id": teacher_id}
    if course_id:
        query["course_id"] = course_id
    if request.args.get("date"):
        query["date"] = request.args["date"]

    records = list(mongo.db.attendance.find(query, {"_id": 0}))
    return jsonify({"status": "ok", "records": records}), 200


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

    if not is_teacher_assigned(teacher_id, data["course_id"]):
        return jsonify({"error": "Unauthorized: You are not assigned to this course"}), 403
    if not _is_student_enrolled_in_course(data["student_id"], data["course_id"]):
        return jsonify({"error": "Student is not enrolled in this course"}), 403
    valid, validation_error = validate_marks_data(data)
    if not valid:
        return jsonify({"error": validation_error}), 400

    percent = (float(data["marks_obtained"]) / float(data["total_marks"])) * 100

    mongo.db.marks.insert_one({
        "teacher_id": teacher_id,
        "course_id": data["course_id"],
        "student_id": data["student_id"],
        "assessment": data["assessment"],
        "marks_obtained": float(data["marks_obtained"]),
        "total_marks": float(data["total_marks"]),
        "percentage": round(percent, 2),
        "date": data.get("date", datetime.utcnow().strftime("%Y-%m-%d")),
        "remarks": data.get("remarks", ""),
        "timestamp": datetime.utcnow()
    })

    mongo.db.logs.insert_one({
        "action": f"Added marks for {data['student_id']} ({data['assessment']})",
        "by": teacher_id,
        "timestamp": datetime.utcnow()
    })

    return jsonify({"status": "ok", "message": "Marks added successfully"}), 201


# --------------------------
# 6️⃣ Update Marks
# --------------------------
@teacher_bp.route("/marks/update", methods=["PUT"])
@jwt_required()
@role_required("Teacher")
def update_marks():
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
    data = request.get_json()

    if not data.get("marks_id"):
        return jsonify({"error": "marks_id required"}), 400
    if not ObjectId.is_valid(str(data["marks_id"])):
        return jsonify({"error": "Invalid marks_id"}), 400

    record = mongo.db.marks.find_one({"_id": ObjectId(data["marks_id"])})
    if not record or record["teacher_id"] != teacher_id:
        return jsonify({"error": "Record not found or unauthorized"}), 404

    update_fields = {}
    if "marks_obtained" in data and "total_marks" in data:
        percent = (float(data["marks_obtained"]) / float(data["total_marks"])) * 100
        update_fields.update({
            "marks_obtained": float(data["marks_obtained"]),
            "total_marks": float(data["total_marks"]),
            "percentage": round(percent, 2)
        })

    if "remarks" in data:
        update_fields["remarks"] = data["remarks"]

    mongo.db.marks.update_one(
        {"_id": ObjectId(data["marks_id"])},
        {"$set": update_fields}
    )

    mongo.db.logs.insert_one({
        "action": f"Updated marks ({data['marks_id']})",
        "by": teacher_id,
        "timestamp": datetime.utcnow()
    })

    return jsonify({"status": "ok", "message": "Marks updated successfully"}), 200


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

    pipeline = [
        {"$match": {"teacher_id": teacher_id, "course_id": course_id}},
        {"$group": {
            "_id": "$student_id",
            "present": {"$sum": {"$cond": [{"$eq": ["$status", "Present"]}, 1, 0]}},
            "total": {"$sum": 1}
        }},
        {"$project": {"student_id": "$_id", "_id": 0,
                      "present": 1, "total": 1,
                      "percent": {"$multiply": [{"$divide": ["$present", "$total"]}, 100]}}}
    ]
    summary = list(mongo.db.attendance.aggregate(pipeline))

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    y = height - inch
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(inch, y, f"Attendance Report - {course_id}")
    y -= 0.4 * inch

    pdf.setFont("Helvetica", 11)
    pdf.drawString(inch, y, "Student ID")
    pdf.drawString(3.5 * inch, y, "Present / Total")
    pdf.drawString(5.5 * inch, y, "Percentage")
    y -= 0.3 * inch

    for rec in summary:
        pdf.drawString(inch, y, rec["student_id"])
        pdf.drawString(3.5 * inch, y, f"{rec['present']} / {rec['total']}")
        pdf.drawString(5.5 * inch, y, f"{round(rec['percent'], 2)}%")
        y -= 0.25 * inch
        if y < inch:
            pdf.showPage()
            y = height - inch
            pdf.setFont("Helvetica", 11)

    pdf.save()
    buffer.seek(0)
    filename = f"attendance_{course_id}.pdf"

    mongo.db.logs.insert_one({
        "action": f"Exported attendance report for {course_id}",
        "by": teacher_id,
        "timestamp": datetime.utcnow()
    })

    return send_file(buffer, as_attachment=True, download_name=filename, mimetype="application/pdf")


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

    att_pipeline = [
        {"$match": {"teacher_id": teacher_id}},
        {"$group": {"_id": "$course_id", "avg": {"$avg": {"$cond": [{"$eq": ["$status", "Present"]}, 1, 0]}}}},
        {"$project": {"course_id": "$_id", "_id": 0, "attendance_percent": {"$multiply": ["$avg", 100]}}}
    ]
    att_data = list(mongo.db.attendance.aggregate(att_pipeline))

    marks_pipeline = [
        {"$match": {"teacher_id": teacher_id}},
        {"$group": {"_id": "$course_id", "avg_marks": {"$avg": "$percentage"}}},
        {"$project": {"course_id": "$_id", "_id": 0, "avg_marks": {"$round": ["$avg_marks", 2]}}}
    ]
    marks_data = list(mongo.db.marks.aggregate(marks_pipeline))

    combined = {}
    for a in att_data:
        combined[a["course_id"]] = {"attendance_percent": a["attendance_percent"]}
    for m in marks_data:
        if m["course_id"] in combined:
            combined[m["course_id"]]["avg_marks"] = m["avg_marks"]
        else:
            combined[m["course_id"]] = {"avg_marks": m["avg_marks"]}

    overall_att = round(sum([v.get("attendance_percent", 0) for v in combined.values()]) / len(combined), 2)
    overall_marks = round(sum([v.get("avg_marks", 0) for v in combined.values()]) / len(combined), 2)

    return jsonify({
        "status": "ok",
        "analytics": {
            "overall_attendance_avg": overall_att,
            "overall_marks_avg": overall_marks,
            "course_summary": combined
        }
    }), 200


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
        mongo.db.resources.insert_one(file_record)
        return jsonify(success_response(
            data={"file_id": file_record["file_id"], "filename": file_record["title"]},
            message="Video link added successfully",
        )), 201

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
        file_path = organize_by_date(UPLOAD_FOLDER, file_record['unique_filename'])
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        file.save(file_path)
    except Exception as e:
        return jsonify(error_response(f"File save failed: {str(e)}")), 500

    # Add file path to record
    file_record['file_path'] = file_path

    # Save to database
    mongo.db.resources.insert_one(file_record)

    mongo.db.logs.insert_one({
        "action": f"Resource uploaded: {file_record['original_filename']} for {course_id}",
        "by": teacher_id,
        "timestamp": datetime.utcnow()
    })

    return jsonify(success_response(
        data={
            "file_id": file_record['file_id'],
            "filename": file_record['original_filename']
        },
        message="Resource uploaded successfully"
    )), 201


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

    resources = list(mongo.db.resources.find(query, {"_id": 0, "file_path": 0}).sort("uploaded_at", -1))
    for resource in resources:
        course = mongo.db.courses.find_one(
            {"course_id": resource.get("related_id")}, {"_id": 0, "name": 1, "course_name": 1}
        )
        resource["resource_id"] = resource.get("file_id")
        resource["title"] = resource.get("title", resource.get("original_filename", "Course resource"))
        resource["type"] = resource.get("resource_type", "other")
        resource["upload_date"] = resource.get("uploaded_at")
        resource["course_name"] = (
            (course or {}).get("name", (course or {}).get("course_name", ""))
        )
    return jsonify(success_response(data={"resources": resources})), 200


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

    # Find resource
    resource = mongo.db.resources.find_one({
        "file_id": file_id, "uploaded_by": teacher_id, "is_active": True
    })
    if not resource:
        return jsonify(error_response("Resource not found or unauthorized")), 404

    # Soft delete
    mongo.db.resources.update_one(
        {"file_id": file_id},
        {"$set": {"is_active": False, "deleted_at": datetime.utcnow()}}
    )

    mongo.db.logs.insert_one({
        "action": f"Resource deleted: {resource.get('original_filename', resource.get('title', 'Video link'))}",
        "by": teacher_id,
        "timestamp": datetime.utcnow()
    })

    return jsonify(success_response(message="Resource deleted successfully")), 200


@teacher_bp.route("/download-resource/<file_id>", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def download_resource(file_id):
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
    resource = mongo.db.resources.find_one(
        {"file_id": file_id, "uploaded_by": teacher_id, "is_active": True}
    )
    if not resource or resource.get("resource_type") == "video":
        return jsonify(error_response("Resource file not found")), 404
    if not is_teacher_assigned(teacher_id, resource.get("related_id")):
        return jsonify(error_response("You are not assigned to this course")), 403
    file_path = resource.get("file_path")
    if not file_path or not os.path.isfile(file_path):
        return jsonify(error_response("Resource file is missing from storage")), 404
    root = os.path.abspath(UPLOAD_FOLDER)
    resolved = os.path.abspath(file_path)
    try:
        within_upload_root = os.path.commonpath([root, resolved]) == root
    except ValueError:
        within_upload_root = False
    if not within_upload_root:
        return jsonify(error_response("Invalid resource path")), 400
    mongo.db.resources.update_one(
        {"file_id": file_id}, {"$inc": {"download_count": 1}}
    )
    return send_file(
        resolved,
        as_attachment=True,
        download_name=resource.get("original_filename", "course-resource"),
    )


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

    announcement = {
        "announcement_id": f"ANN{random.randint(100000, 999999)}",
        "course_id": course_id,
        "title": sanitize_input(title),
        "content": sanitize_input(content, max_length=2000),
        "priority": priority,
        "created_by": teacher_id,
        "created_at": datetime.utcnow(),
        "is_active": True
    }

    mongo.db.announcements.insert_one(announcement)

    mongo.db.logs.insert_one({
        "action": f"Announcement created: {title} for {course_id}",
        "by": teacher_id,
        "timestamp": datetime.utcnow()
    })

    return jsonify(success_response(
        data={"announcement_id": announcement["announcement_id"]},
        message="Announcement created successfully"
    )), 201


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

    query = {"created_by": teacher_id, "is_active": True}
    if course_id:
        query["course_id"] = course_id

    announcements = list(
        mongo.db.announcements.find(query, {"_id": 0}).sort("created_at", -1)
    )

    return jsonify(success_response(data={"announcements": announcements})), 200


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

    # Add teacher_id and timestamp to each record
    for record in valid:
        record["teacher_id"] = teacher_id
        record["timestamp"] = datetime.utcnow()

        # Verify teacher is assigned to course
        if not is_teacher_assigned(teacher_id, record["course_id"]):
            return jsonify(error_response(
                f"Unauthorized: Not assigned to course {record['course_id']}"
            )), 403
        if not _is_student_enrolled_in_course(record["student_id"], record["course_id"]):
            return jsonify(error_response("Student is not enrolled in the assigned course")), 403

    # Insert all valid records
    mongo.db.attendance.insert_many(valid)

    mongo.db.logs.insert_one({
        "action": f"Bulk attendance uploaded: {len(valid)} records",
        "by": teacher_id,
        "timestamp": datetime.utcnow()
    })

    response_data = {
        "inserted": len(valid),
        "failed": len(invalid)
    }
    if invalid:
        response_data["errors"] = invalid

    return jsonify(success_response(
        data=response_data,
        message=f"Bulk upload complete. {len(valid)} records inserted."
    )), 201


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

    # Add teacher_id and timestamp to each record
    for record in valid:
        record["teacher_id"] = teacher_id
        record["timestamp"] = datetime.utcnow()
        record["date"] = record.get("date", datetime.utcnow().strftime("%Y-%m-%d"))

        # Verify teacher is assigned to course
        if not is_teacher_assigned(teacher_id, record["course_id"]):
            return jsonify(error_response(
                f"Unauthorized: Not assigned to course {record['course_id']}"
            )), 403
        if not _is_student_enrolled_in_course(record["student_id"], record["course_id"]):
            return jsonify(error_response("Student is not enrolled in the assigned course")), 403

    # Insert all valid records
    mongo.db.marks.insert_many(valid)

    mongo.db.logs.insert_one({
        "action": f"Bulk marks uploaded: {len(valid)} records",
        "by": teacher_id,
        "timestamp": datetime.utcnow()
    })

    response_data = {
        "inserted": len(valid),
        "failed": len(invalid)
    }
    if invalid:
        response_data["errors"] = invalid

    return jsonify(success_response(
        data=response_data,
        message=f"Bulk upload complete. {len(valid)} records inserted."
    )), 201


@teacher_bp.route("/my-courses", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def list_teacher_courses():
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
    assignments = list(mongo.db.teacher_assignments.find(
        {"teacher_id": teacher_id}, {"_id": 0, "course_id": 1}
    ))
    course_ids = list(dict.fromkeys(item["course_id"] for item in assignments if item.get("course_id")))
    courses = list(mongo.db.courses.find(
        {"course_id": {"$in": course_ids}}, {"_id": 0}
    ))
    for course in courses:
        students = _teacher_course_students(course["course_id"])
        course["course_name"] = course.get("name", course.get("course_name", ""))
        course["course_code"] = course.get("code", course.get("course_code", ""))
        course["student_count"] = len(students)
    return jsonify(courses), 200


@teacher_bp.route("/course-students/<course_id>", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def list_course_students(course_id):
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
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
    records = list(mongo.db.attendance.find(
        {"teacher_id": teacher_id}, {"_id": 0}
    ).sort([("date", -1), ("timestamp", -1)]))
    grouped = {}
    for record in records:
        key = (record.get("course_id"), record.get("date"), record.get("period"))
        row = grouped.setdefault(key, {
            "course_id": key[0], "date": key[1], "period": key[2],
            "present_count": 0, "absent_count": 0, "attendance_count": 0,
        })
        row["attendance_count"] += 1
        if str(record.get("status", "")).lower() == "present":
            row["present_count"] += 1
        elif str(record.get("status", "")).lower() == "absent":
            row["absent_count"] += 1
    courses = {
        course["course_id"]: course.get("name", course.get("course_name", course["course_id"]))
        for course in mongo.db.courses.find(
            {"course_id": {"$in": list({key[0] for key in grouped})}},
            {"_id": 0, "course_id": 1, "name": 1, "course_name": 1},
        )
    }
    return jsonify([
        {**row, "course_name": courses.get(row["course_id"], row["course_id"])}
        for row in grouped.values()
    ]), 200


@teacher_bp.route("/marks-history", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def teacher_marks_history():
    teacher_id = get_jwt_identity()
    teacher_id = teacher_id if isinstance(teacher_id, str) else teacher_id.get("user_id")
    records = list(mongo.db.marks.find(
        {"teacher_id": teacher_id}, {"_id": 0}
    ).sort([("date", -1), ("timestamp", -1)]))
    grouped = {}
    for record in records:
        assessment = record.get("assessment", record.get("assessment_type", "Assessment"))
        key = (record.get("course_id"), assessment, record.get("date"), record.get("total_marks"))
        row = grouped.setdefault(key, {
            "course_id": key[0], "assessment_type": assessment,
            "date": key[2], "total_marks": key[3], "student_count": 0,
        })
        row["student_count"] += 1
    courses = {
        course["course_id"]: course.get("name", course.get("course_name", course["course_id"]))
        for course in mongo.db.courses.find(
            {"course_id": {"$in": list({key[0] for key in grouped})}},
            {"_id": 0, "course_id": 1, "name": 1, "course_name": 1},
        )
    }
    return jsonify([
        {**row, "course_name": courses.get(row["course_id"], row["course_id"])}
        for row in grouped.values()
    ]), 200


def _serialize_teacher_message(message):
    sender = mongo.db.users.find_one(
        {"user_id": message.get("sender_id")}, {"_id": 0, "full_name": 1}
    ) or {}
    recipient = mongo.db.users.find_one(
        {"user_id": message.get("receiver_id")}, {"_id": 0, "full_name": 1}
    ) or {}
    return {
        "message_id": message.get("message_id"),
        "sender_id": message.get("sender_id"),
        "receiver_id": message.get("receiver_id"),
        "sender_name": sender.get("full_name", message.get("sender_id")),
        "recipient_name": recipient.get("full_name", message.get("receiver_id", "Course students")),
        "subject": message.get("subject", ""),
        "content": message.get("message", ""),
        "created_at": message.get("timestamp"),
        "is_read": message.get("status") == "read",
    }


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

    if recipient_type == "course":
        if not is_teacher_assigned(teacher_id, recipient_id):
            return jsonify(error_response("You are not assigned to this course")), 403
        recipients = [student["user_id"] for student in _teacher_course_students(recipient_id)]
    else:
        course_ids = get_teacher_courses(teacher_id)
        student = mongo.db.users.find_one(
            {"user_id": recipient_id, "role": "Student"}, {"_id": 0, "user_id": 1}
        )
        if not student or not any(
            student["user_id"] == enrolled.get("user_id")
            for course_id in course_ids
            for enrolled in _teacher_course_students(course_id)
        ):
            return jsonify(error_response("Student is not enrolled in your courses")), 403
        recipients = [student["user_id"]]

    if not recipients:
        return jsonify(error_response("No students are enrolled in this course")), 400
    now = datetime.utcnow()
    mongo.db.messages.insert_many([
        {
            "message_id": str(uuid4()), "sender_id": teacher_id,
            "receiver_id": recipient, "subject": subject,
            "message": content, "timestamp": now, "status": "unread",
        }
        for recipient in recipients
    ])
    return jsonify({"status": "ok", "sent": len(recipients)}), 201


@teacher_bp.route("/messages/inbox", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def teacher_message_inbox():
    teacher_id = get_jwt_identity()
    messages = list(mongo.db.messages.find(
        {"receiver_id": teacher_id}, {"_id": 0}
    ).sort("timestamp", -1))
    return jsonify([_serialize_teacher_message(message) for message in messages]), 200


@teacher_bp.route("/messages/sent", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def teacher_sent_messages():
    teacher_id = get_jwt_identity()
    messages = list(mongo.db.messages.find(
        {"sender_id": teacher_id}, {"_id": 0}
    ).sort("timestamp", -1))
    return jsonify([_serialize_teacher_message(message) for message in messages]), 200


@teacher_bp.route("/messages/<message_id>", methods=["GET"])
@jwt_required()
@role_required("Teacher")
def teacher_message_detail(message_id):
    teacher_id = get_jwt_identity()
    message = mongo.db.messages.find_one(
        {
            "message_id": message_id,
            "$or": [{"sender_id": teacher_id}, {"receiver_id": teacher_id}],
        },
        {"_id": 0},
    )
    if not message:
        return jsonify(error_response("Message not found")), 404
    if message.get("receiver_id") == teacher_id:
        mongo.db.messages.update_one(
            {"message_id": message_id, "receiver_id": teacher_id},
            {"$set": {"status": "read", "read_at": datetime.utcnow()}},
        )
        message["status"] = "read"
    return jsonify(_serialize_teacher_message(message)), 200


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
    if not mongo.db.users.find_one({"user_id": student_id, "role": "Student"}):
        return jsonify(error_response("Student not found")), 404

    # Build query
    query = {"student_id": student_id}
    if not is_teacher_assigned(teacher_id, course_id):
        return jsonify(error_response("Unauthorized: Not assigned to this course")), 403
    if not _is_student_enrolled_in_course(student_id, course_id):
        return jsonify(error_response("Student is not enrolled in this course")), 403
    query["course_id"] = course_id

    # Get marks records
    marks_records = list(mongo.db.marks.find(query, {"_id": 0}))

    # Analyze performance
    analysis = get_student_performance_analysis(marks_records)

    # Get attendance summary
    attendance_records = list(mongo.db.attendance.find(query, {"_id": 0}))
    attendance_summary = get_attendance_summary(attendance_records)

    return jsonify(success_response(data={
        "student_id": student_id,
        "performance_analysis": analysis,
        "attendance_summary": attendance_summary
    })), 200
