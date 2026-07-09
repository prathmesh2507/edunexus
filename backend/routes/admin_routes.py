# backend/routes/admin_routes.py
from flask import Blueprint, request, jsonify, send_file
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from extensions import mongo
from middleware.auth_middleware import role_required
from datetime import datetime
from bson import ObjectId
import io, json, random, string

# utilities from your project
from utils.id_generator import generate_unique_id
from utils.security import hash_password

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
    dept = mongo.db.departments.find_one({"assigned_admin": user_id})
    return dept.get("department_key") if dept else None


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

    data = request.get_json()
    user_id = data.get("student_id")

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
    max_load = int(data.get("max_load", 6))

    department_key = get_admin_department_key(admin_user_id)

    if not (full_name and email and department_key):
        return jsonify({"msg": "full_name, email and department_key required"}), 422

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

    data = request.get_json()

    teacher_id = data.get("teacher_id")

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

    data = request.get_json()
    teacher_id = data.get("teacher_id")
    password = data.get("password")

    if not teacher_id or not password:
        return jsonify({"msg": "Missing fields"}), 400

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