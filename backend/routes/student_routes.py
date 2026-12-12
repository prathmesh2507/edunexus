from flask import Blueprint, g, jsonify, request, send_file
from flask import current_app
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import inch
from uuid import uuid4
from middleware.auth_middleware import role_required
from models.marks_model import calculate_grade

student_bp = Blueprint("student_bp", __name__)


@student_bp.route("/finance/account", methods=["GET"])
@jwt_required()
@role_required("Student")
def student_finance_account():
    student = _relational_student()
    if not student:
        return jsonify({"error": "Student not found"}), 404
    from extensions import db
    from models.relational import (
        FeePayment,
        FeeStructure,
        StudentFeeAssignment,
    )

    assignments = StudentFeeAssignment.query.filter_by(
        organization_id=student.organization_id,
        student_id=student.id,
    ).all()
    accounts = []
    for assignment in assignments:
        structure = db.session.get(FeeStructure, assignment.fee_structure_id)
        if not structure or structure.organization_id != student.organization_id:
            continue
        paid = sum(
            (
                payment.amount
                for payment in FeePayment.query.filter_by(
                    organization_id=student.organization_id,
                    assignment_id=assignment.id,
                ).all()
            ),
            Decimal("0"),
        )
        payable = max(
            Decimal("0"),
            Decimal(str(structure.amount))
            - Decimal(str(assignment.concession_amount)),
        )
        outstanding = max(Decimal("0"), payable - paid)
        accounts.append(
            {
                "assignment_id": str(assignment.id),
                "fee_name": structure.name,
                "fee_amount": str(structure.amount),
                "concession_amount": str(assignment.concession_amount),
                "payable_amount": str(payable),
                "paid_amount": str(paid),
                "outstanding_amount": str(outstanding),
                "due_on": structure.due_on.isoformat() if structure.due_on else None,
                "status": (
                    "waived"
                    if assignment.status == "waived"
                    else "paid"
                    if outstanding == 0
                    else "partial"
                    if paid > 0
                    else "pending"
                ),
            }
        )
    return jsonify({"status": "ok", "accounts": accounts}), 200


@student_bp.route("/finance/payments", methods=["GET"])
@jwt_required()
@role_required("Student")
def student_finance_payments():
    student = _relational_student()
    if not student:
        return jsonify({"error": "Student not found"}), 404
    from models.relational import FeePayment

    payments = (
        FeePayment.query.filter_by(
            organization_id=student.organization_id,
            student_id=student.id,
        )
        .order_by(FeePayment.received_at.desc())
        .all()
    )
    return jsonify(
        {
            "status": "ok",
            "payments": [
                {
                    "payment_id": str(payment.id),
                    "amount": str(payment.amount),
                    "method": payment.method,
                    "reference": payment.reference,
                    "received_at": payment.received_at.isoformat(),
                    "gateway_confirmed": False,
                    "record_type": "manual",
                }
                for payment in payments
            ],
        }
    ), 200


@student_bp.route("/finance/payments/<payment_id>/receipt", methods=["GET"])
@jwt_required()
@role_required("Student")
def student_finance_receipt(payment_id):
    from uuid import UUID
    from extensions import db
    from models.relational import FeePayment, FeeStructure, StudentFeeAssignment

    student = _relational_student()
    if not student:
        return jsonify({"error": "Student not found"}), 404
    try:
        payment_uuid = UUID(str(payment_id))
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid payment_id"}), 422
    payment = FeePayment.query.filter_by(
        id=payment_uuid,
        organization_id=student.organization_id,
        student_id=student.id,
    ).first()
    if not payment:
        return jsonify({"error": "Payment not found"}), 404
    assignment = db.session.get(StudentFeeAssignment, payment.assignment_id)
    structure = (
        db.session.get(FeeStructure, assignment.fee_structure_id)
        if assignment
        else None
    )
    return jsonify(
        {
            "receipt": {
                "payment_id": str(payment.id),
                "student_id": student.public_id or str(student.id),
                "student_name": student.full_name,
                "fee_name": structure.name if structure else None,
                "amount": str(payment.amount),
                "method": payment.method,
                "reference": payment.reference,
                "received_at": payment.received_at.isoformat(),
                "record_type": "manual",
                "gateway_confirmed": False,
            }
        }
    ), 200


@student_bp.route("/finance/installments", methods=["GET"])
@jwt_required()
@role_required("Student")
def student_finance_installments():
    from models.relational import FeeInstallment, StudentFeeAssignment

    student = _relational_student()
    if not student:
        return jsonify({"error": "Student not found"}), 404
    assignments = StudentFeeAssignment.query.filter_by(
        organization_id=student.organization_id,
        student_id=student.id,
    ).all()
    assignment_ids = [assignment.id for assignment in assignments]
    if not assignment_ids:
        return jsonify({"status": "ok", "installments": []}), 200
    installments = (
        FeeInstallment.query.filter(
            FeeInstallment.organization_id == student.organization_id,
            FeeInstallment.assignment_id.in_(assignment_ids),
        )
        .order_by(FeeInstallment.due_on)
        .all()
    )
    return jsonify(
        {
            "status": "ok",
            "installments": [
                {
                    "installment_id": str(item.id),
                    "name": item.name,
                    "amount": str(item.amount),
                    "due_on": item.due_on.isoformat() if item.due_on else None,
                    "status": item.status,
                }
                for item in installments
            ],
        }
    ), 200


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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503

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
                Assessment.status == "published",
                Assessment.published_at.is_not(None),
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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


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
                Assessment.status == "published",
                Assessment.published_at.is_not(None),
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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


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
                Assessment.status == "published",
                Assessment.published_at.is_not(None),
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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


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
            request_type="profile_update",
            subject="Profile update",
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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# --------------------------
# General Student Requests
# --------------------------
@student_bp.route("/requests", methods=["GET", "POST"])
@jwt_required()
@role_required("Student")
def student_requests():
    from extensions import db
    from models.relational import ProfileUpdateRequest

    student = _relational_student()
    if not student:
        return jsonify({"error": "Student not found"}), 404

    if request.method == "GET":
        requests = (
            ProfileUpdateRequest.query.filter_by(
                organization_id=student.organization_id,
                student_id=student.id,
            )
            .order_by(ProfileUpdateRequest.created_at.desc())
            .all()
        )
        return jsonify(
            {
                "requests": [
                    {
                        "request_id": str(item.id),
                        "request_type": item.request_type,
                        "subject": item.subject or "",
                        "details": item.requested_changes,
                        "status": item.status,
                        "review_notes": item.review_notes or "",
                        "requested_at": item.created_at.isoformat() if item.created_at else None,
                        "reviewed_at": item.reviewed_at.isoformat() if item.reviewed_at else None,
                    }
                    for item in requests
                ]
            }
        ), 200

    data = request.get_json(silent=True) or {}
    request_type = str(data.get("request_type") or "").strip().lower()
    subject = str(data.get("subject") or "").strip()
    details = data.get("details")
    if request_type not in {"leave", "document", "academic", "general"}:
        return jsonify({"error": "request_type must be leave, document, academic, or general"}), 422
    if not subject:
        return jsonify({"error": "subject is required"}), 422
    if not isinstance(details, dict) or not details:
        return jsonify({"error": "details must be a non-empty object"}), 422
    safe_details = {
        str(key)[:80]: str(value).strip()[:2000]
        for key, value in details.items()
        if isinstance(key, str) and isinstance(value, (str, int, float, bool))
    }
    if not safe_details:
        return jsonify({"error": "details contain no supported values"}), 422
    item = ProfileUpdateRequest(
        organization_id=student.organization_id,
        student_id=student.id,
        request_type=request_type,
        subject=subject[:240],
        requested_changes=safe_details,
        status="pending",
    )
    db.session.add(item)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Student request creation failed")
        return jsonify({"error": "Request could not be created"}), 500
    return jsonify({"status": "ok", "request_id": str(item.id)}), 201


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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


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
                Assessment.status == "published",
                Assessment.published_at.is_not(None),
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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@student_bp.route("/download-material/<file_id>", methods=["GET"])
@jwt_required()
@role_required("Student")
def download_course_resource(file_id):
    student_id = get_jwt_identity()
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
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
        try:
            from services.storage import get_storage_provider

            file_bytes = get_storage_provider(current_app).read(
                resource.storage_key
            )
        except FileNotFoundError:
            return jsonify({"error": "Resource file is unavailable"}), 404
        except (ValueError, OSError):
            return jsonify({"error": "Invalid resource storage key"}), 400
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
            BytesIO(file_bytes),
            as_attachment=True,
            download_name=metadata.get("original_filename") or "course-resource",
        )
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# --------------------------
# 8️⃣ Get Announcements
# --------------------------
@student_bp.route("/examinations", methods=["GET"])
@jwt_required()
@role_required("Student")
def student_examinations():
    from models.relational import Assessment, Course, Enrollment

    student = _relational_student()
    if not student:
        return jsonify({"error": "Student not found"}), 404
    course_ids = [
        enrollment.course_id
        for enrollment in Enrollment.query.filter_by(
            organization_id=student.organization_id,
            student_id=student.id,
            status="active",
        ).all()
    ]
    if not course_ids:
        return jsonify({"examinations": []}), 200
    assessments = (
        Assessment.query.join(
            Course,
            (Course.id == Assessment.course_id)
            & (Course.organization_id == Assessment.organization_id),
        )
        .filter(
            Assessment.organization_id == student.organization_id,
            Assessment.course_id.in_(course_ids),
            Assessment.status.in_(["scheduled", "completed", "published"]),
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
                    "scheduled_at": item.scheduled_at.isoformat() if item.scheduled_at else None,
                    "duration_minutes": item.duration_minutes,
                    "instructions": item.instructions or "",
                    "status": item.status,
                    "published_at": item.published_at.isoformat() if item.published_at else None,
                }
                for item in assessments
            ]
        }
    ), 200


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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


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
                Assessment.status == "published",
                Assessment.published_at.is_not(None),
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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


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
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503
