from flask import Blueprint, jsonify, request, send_file
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime
from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import inch
from extensions import mongo
from middleware.auth_middleware import role_required

student_bp = Blueprint("student_bp", __name__)

# --------------------------
# 🧠 Helper
# --------------------------
def get_student_courses(student_id):
    user = mongo.db.users.find_one({"user_id": student_id}, {"enrolled_courses": 1, "_id": 0})
    return user.get("enrolled_courses", []) if user else []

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
            "total_courses": len(get_student_courses(student_id))
        }
    }), 200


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


# --------------------------
# 3️⃣ View Marks / Performance
# --------------------------
@student_bp.route("/marks/view", methods=["GET"])
@jwt_required()
@role_required("Student")
def view_marks():
    student_id = get_jwt_identity()
    student_id = student_id if isinstance(student_id, str) else student_id.get("user_id")
    course_id = request.args.get("course_id")

    query = {"student_id": student_id}
    if course_id:
        query["course_id"] = course_id

    records = list(mongo.db.marks.find(query, {"_id": 0}))
    return jsonify({"status": "ok", "marks": records}), 200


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

    teacher_id = data.get("teacher_id")
    updated_fields = data.get("updated_fields")

    if not teacher_id or not updated_fields:
        return jsonify({"error": "Missing teacher_id or updated_fields"}), 400

    mongo.db.update_requests.insert_one({
        "student_id": student_id,
        "teacher_id": teacher_id,
        "updated_fields": updated_fields,
        "status": "Pending",
        "requested_at": datetime.utcnow()
    })

    return jsonify({"status": "ok", "message": "Update request sent to teacher"}), 201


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
    message = data.get("message")
    if not teacher_id or not message:
        return jsonify({"error": "teacher_id and message required"}), 400

    mongo.db.messages.insert_one({
        "sender_id": student_id,
        "receiver_id": teacher_id,
        "message": message,
        "role": "student",
        "timestamp": datetime.utcnow()
    })
    return jsonify({"status": "ok", "message": "Message sent"}), 201


@student_bp.route("/messages", methods=["GET"])
@jwt_required()
@role_required("Student")
def get_messages():
    student_id = get_jwt_identity()
    student_id = student_id if isinstance(student_id, str) else student_id.get("user_id")

    msgs = list(
        mongo.db.messages.find({"$or": [
            {"sender_id": student_id},
            {"receiver_id": student_id}
        ]}, {"_id": 0}).sort("timestamp", -1)
    )
    return jsonify({"status": "ok", "messages": msgs}), 200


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
    marks = list(mongo.db.marks.find({"student_id": student_id}, {"_id": 0}))
    attendance = list(mongo.db.attendance.find({"student_id": student_id}, {"_id": 0}))

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    y = height - inch

    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(inch, y, f"Performance Report - {user.get('full_name')}")
    y -= 0.3 * inch
    pdf.setFont("Helvetica", 11)
    pdf.drawString(inch, y, f"Student ID: {student_id}")
    y -= 0.2 * inch
    pdf.drawString(inch, y, f"Course Program: {user.get('course_program', 'N/A')}")
    y -= 0.4 * inch

    pdf.setFont("Helvetica-Bold", 12)
    pdf.drawString(inch, y, "Subject")
    pdf.drawString(3.5 * inch, y, "Marks %")
    pdf.drawString(5.5 * inch, y, "Attendance %")
    y -= 0.25 * inch
    pdf.setFont("Helvetica", 11)

    # Aggregate
    for m in marks:
        att_match = [a for a in attendance if a["course_id"] == m["course_id"]]
        att_percent = "N/A"
        if att_match:
            total = len(att_match)
            present = len([a for a in att_match if a["status"] == "Present"])
            att_percent = round((present / total) * 100, 2)
        pdf.drawString(inch, y, m["course_id"])
        pdf.drawString(3.5 * inch, y, f"{m.get('percentage', 0)}%")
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
