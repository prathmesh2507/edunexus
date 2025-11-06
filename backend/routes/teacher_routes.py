from flask import Blueprint, jsonify, request, send_file
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime
from bson import ObjectId
from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import inch
from extensions import mongo
from middleware.auth_middleware import role_required
import random

teacher_bp = Blueprint("teacher_bp", __name__)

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

    student_count = mongo.db.users.count_documents(
        {"role": "Student", "enrolled_courses": {"$in": course_ids}}
    )

    pending_reqs = mongo.db.update_requests.count_documents(
        {"status": "Pending", "teacher_id": teacher_id}
    )

    logs = list(
        mongo.db.logs.find({"by": teacher_id}, {"_id": 0})
        .sort("timestamp", -1)
        .limit(10)
    )

    return jsonify({
        "status": "ok",
        "dashboard": {
            "teacher_id": teacher_id,
            "total_courses": len(courses),
            "total_students": student_count,
            "pending_requests": pending_reqs,
            "courses": courses,
            "recent_logs": logs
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
    data = request.get_json()

    required = ["course_id", "student_id", "date", "period", "status"]
    if not all(k in data for k in required):
        return jsonify({"error": "Missing required fields"}), 400

    if not is_teacher_assigned(teacher_id, data["course_id"]):
        return jsonify({"error": "Unauthorized: You are not assigned to this course"}), 403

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
    data = request.get_json()

    if not data.get("attendance_id") or not data.get("status"):
        return jsonify({"error": "attendance_id and status required"}), 400

    record = mongo.db.attendance.find_one({"_id": ObjectId(data["attendance_id"])})
    if not record or record["teacher_id"] != teacher_id:
        return jsonify({"error": "Record not found or unauthorized"}), 404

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
    data = request.get_json()

    required = ["course_id", "student_id", "assessment", "marks_obtained", "total_marks"]
    if not all(k in data for k in required):
        return jsonify({"error": "Missing fields"}), 400

    if not is_teacher_assigned(teacher_id, data["course_id"]):
        return jsonify({"error": "Unauthorized: You are not assigned to this course"}), 403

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
