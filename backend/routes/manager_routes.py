from flask import Blueprint, request, jsonify, send_file, current_app, g
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from extensions import bcrypt, db
from models.relational import (
    AcademicPeriod,
    AuditEvent,
    BackupRecord,
    OrganizationalUnit,
    SystemSetting,
    User,
)
from middleware.auth_middleware import role_required
from datetime import datetime, date
from decimal import Decimal, InvalidOperation
from uuid import UUID
import random, string, io, json, os
import secrets
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from docx import Document
from openpyxl import Workbook
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib import colors
from utils.backup_scheduler import schedule_backup
from services.auth_service import revoke_user_sessions
from services.account_lifecycle import (
    deliver_account_activation,
    issue_activation_token,
)


manager_bp = Blueprint("manager_bp", __name__)


# ------------------------------
# Utility: Department Key Generator
# ------------------------------
def generate_department_key(name):
    prefix = "".join([word[0].upper() for word in name.split()[:2]])
    random_digits = "".join(random.choices(string.digits, k=6))
    return f"DEPT-{prefix}-{random_digits}"


def _postgres_enabled():
    return current_app.config.get("DATABASE_BACKEND") == "postgres"


def _department_query(department_key):
    return OrganizationalUnit.query.filter_by(
        organization_id=getattr(g, "organization_id", None),
        unit_type="department",
        code=department_key,
    )


def _audit_manager_action(action, resource_type, resource_id=None, details=None):
    db.session.add(
        AuditEvent(
            organization_id=getattr(g, "organization_id", None),
            actor_id=getattr(g, "user_id", None),
            action=action,
            outcome="success",
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id is not None else None,
            event_details=details or {},
        )
    )


def _serialize_department(department):
    settings = department.settings or {}
    return {
        "name": department.name,
        "description": settings.get("description", ""),
        "department_key": department.code,
        "created_at": department.created_at,
    }


# ------------------------------
# 1️⃣ CREATE DEPARTMENT
# ------------------------------
@manager_bp.route("/create-department", methods=["POST"])
@jwt_required()
@role_required("Manager")
def create_department():
    data = request.get_json(silent=True) or {}
    name = data.get("name")
    description = data.get("description", "")

    if not name or not isinstance(name, str):
        return jsonify({"msg": "Department name is required and must be a string"}), 422
    name = name.strip()
    if not name:
        return jsonify({"msg": "Department name is required and must be a string"}), 422

    if _postgres_enabled():
        organization_id = getattr(g, "organization_id", None)
        if not organization_id:
            return jsonify({"error": "Manager account has no organization"}), 403
        if OrganizationalUnit.query.filter(
            OrganizationalUnit.organization_id == organization_id,
            OrganizationalUnit.unit_type == "department",
            func.lower(OrganizationalUnit.name) == name.lower(),
        ).first():
            return jsonify({"msg": "Department already exists"}), 400
        department_key = generate_department_key(name)
        department = OrganizationalUnit(
            organization_id=organization_id,
            unit_type="department",
            name=name,
            code=department_key,
            settings={
                "description": (
                    description.strip() if isinstance(description, str) else ""
                )
            },
            is_active=True,
        )
        try:
            db.session.add(department)
            db.session.flush()
            _audit_manager_action(
                "department.created",
                "organizational_unit",
                department.id,
                {"department_key": department_key},
            )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"msg": "Department already exists"}), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL department creation failed")
            return jsonify({"error": "Department creation failed"}), 500
        return jsonify(
            {
                "status": "ok",
                "msg": "Department created successfully",
                "department_key": department_key,
            }
        ), 201
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# ------------------------------
# 2️⃣ GET ALL DEPARTMENTS
# ------------------------------
@manager_bp.route("/departments", methods=["GET"])
@jwt_required()
@role_required("Manager")
def get_departments():
    if _postgres_enabled():
        departments = (
            OrganizationalUnit.query.filter_by(
                organization_id=getattr(g, "organization_id", None),
                unit_type="department",
                is_active=True,
            )
            .order_by(OrganizationalUnit.name)
            .all()
        )
        return jsonify(
            {"departments": [_serialize_department(item) for item in departments]}
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# ------------------------------
# 3️⃣ ASSIGN ADMIN TO DEPARTMENT
# ------------------------------
@manager_bp.route("/assign-admin", methods=["POST"])
@jwt_required()
@role_required("Manager")
def assign_admin():
    data = request.get_json(silent=True) or {}
    admin_id = data.get("admin_id")
    department_key = data.get("department_key")

    if not admin_id or not department_key:
        return jsonify({"msg": "admin_id and department_key are required"}), 422
    if _postgres_enabled():
        organization_id = getattr(g, "organization_id", None)
        admin = User.query.filter_by(
            organization_id=organization_id,
            public_id=str(admin_id),
            role="Admin",
        ).first()
        if not admin:
            return jsonify({"msg": "Invalid admin_id or not an Admin"}), 404
        department = _department_query(department_key).first()
        if not department:
            return jsonify({"msg": "Invalid department_key"}), 404
        admin.department_id = department.id
        try:
            _audit_manager_action(
                "admin.department_assigned",
                "user",
                admin.id,
                {"department_key": department_key},
            )
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL admin assignment failed")
            return jsonify({"error": "Admin assignment failed"}), 500
        return jsonify(
            {
                "status": "ok",
                "msg": f"Admin {admin_id} assigned to {department.name}",
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# ------------------------------
# 4️⃣ CREATE YEAR/SEM UNDER DEPARTMENT
# ------------------------------
@manager_bp.route("/create-year-sem", methods=["POST"])
@jwt_required()
@role_required("Manager")
def create_year_sem():
    data = request.get_json(silent=True) or {}
    department_key = data.get("department_key")
    name = data.get("name")
    type_ = data.get("type", "year")
    start_month = data.get("start_month")
    end_month = data.get("end_month")

    if not department_key or not name:
        return jsonify({"msg": "department_key and name are required"}), 422
    if type_ not in {"year", "sem"}:
        return jsonify({"msg": "type must be year or sem"}), 422

    if _postgres_enabled():
        department = _department_query(department_key).first()
        if not department:
            return jsonify({"msg": "Invalid department_key"}), 404
        if not isinstance(name, str) or not name.strip():
            return jsonify({"msg": "A valid year/semester name is required"}), 422
        period = AcademicPeriod(
            organization_id=department.organization_id,
            department_id=department.id,
            name=name.strip(),
            period_type=type_,
            configuration={
                "start_month": start_month,
                "end_month": end_month,
            },
            status="planned",
        )
        try:
            db.session.add(period)
            db.session.flush()
            _audit_manager_action(
                f"academic_period.{type_}_created",
                "academic_period",
                period.id,
                {"department_key": department_key},
            )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"error": "Year/Semester already exists"}), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL academic period creation failed")
            return jsonify({"error": "Year/Semester creation failed"}), 500
        return jsonify(
            {
                "status": "ok",
                "msg": f'{type_.capitalize()} "{period.name}" created under {department.name}',
                "data": {
                    "_id": str(period.id),
                    "department_key": department_key,
                    "name": period.name,
                    "type": type_,
                    **period.configuration,
                    "created_at": period.created_at,
                },
            }
        ), 201
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# ------------------------------
# 5️⃣ VIEW USERS BY ROLE
# ------------------------------
@manager_bp.route("/view-users", methods=["GET"])
@jwt_required()
@role_required("Manager")
def view_users():
    role = request.args.get("role")
    if not role:
        return (
            jsonify(
                {"msg": "Please provide ?role=Admin/Teacher/Student/Librarian/Manager"}
            ),
            400,
        )

    valid_roles = ["Admin", "Teacher", "Student", "Librarian", "Manager"]
    if role not in valid_roles:
        return jsonify({"msg": "Invalid role specified"}), 422

    if _postgres_enabled():
        users = (
            User.query.filter_by(
                organization_id=getattr(g, "organization_id", None),
                role=role,
            )
            .order_by(User.full_name)
            .all()
        )
        return jsonify(
            {
                "count": len(users),
                "users": [
                    {
                        "user_id": user.public_id or str(user.id),
                        "full_name": user.full_name,
                        "email": user.email,
                        "username": user.username,
                        "role": user.role,
                        "is_active": user.is_active,
                        "department_id": (
                            str(user.department_id) if user.department_id else None
                        ),
                    }
                    for user in users
                ],
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# ------------------------------
# 6️⃣ MANAGER DASHBOARD (STATS & GRAPH DATA)
# ------------------------------
@manager_bp.route("/dashboard", methods=["GET"])
@jwt_required()
@role_required("Manager")
def manager_dashboard():
    if _postgres_enabled():
        organization_id = getattr(g, "organization_id", None)
        if not organization_id:
            return jsonify({"error": "Manager account has no organization"}), 403
        from models.relational import (
            AcademicPeriod,
            AttendanceRecord,
            Course,
            ProfileUpdateRequest,
        )
        users = User.query.filter_by(organization_id=organization_id)
        stats = {
            "total_departments": OrganizationalUnit.query.filter_by(
                organization_id=organization_id,
                unit_type="department",
                is_active=True,
            ).count(),
            "total_users": users.count(),
            "total_courses": Course.query.filter_by(
                organization_id=organization_id,
                is_active=True,
            ).count(),
            "admins": users.filter_by(role="Admin").count(),
            "teachers": users.filter_by(role="Teacher").count(),
            "students": users.filter_by(role="Student").count(),
            "librarians": users.filter_by(role="Librarian").count(),
            "attendance_records": AttendanceRecord.query.filter_by(
                organization_id=organization_id
            ).count(),
            "pending_requests": ProfileUpdateRequest.query.filter_by(
                organization_id=organization_id,
                status="pending",
            ).count(),
        }
        active_period = (
            AcademicPeriod.query.filter_by(
                organization_id=organization_id,
                status="active",
            )
            .order_by(AcademicPeriod.starts_on.desc().nullslast())
            .first()
        )
        stats["active_academic_period"] = (
            active_period.name if active_period else None
        )
        return jsonify({"status": "ok", "stats": stats}), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# ------------------------------
# 7️⃣ VIEW SYSTEM LOGS
# ------------------------------
@manager_bp.route("/logs", methods=["GET"])
@jwt_required()
@role_required("Manager")
def view_logs():
    if _postgres_enabled():
        events = (
            AuditEvent.query.filter_by(
                organization_id=getattr(g, "organization_id", None)
            )
            .order_by(AuditEvent.occurred_at.desc())
            .limit(25)
            .all()
        )
        return jsonify(
            {
                "logs": [
                    {
                        "action": event.action,
                        "by": str(event.actor_id) if event.actor_id else None,
                        "timestamp": event.occurred_at,
                        "outcome": event.outcome,
                        "resource_type": event.resource_type,
                        "resource_id": event.resource_id,
                        "details": event.event_details or {},
                    }
                    for event in events
                ]
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# ------------------------------
# 8️⃣ REAL-TIME ANALYTICS
# ------------------------------
@manager_bp.route("/analytics", methods=["GET"])
@jwt_required()
@role_required("Manager")
def analytics():
    if _postgres_enabled():
        users = (
            User.query.filter_by(
                organization_id=getattr(g, "organization_id", None),
                is_active=True,
            )
            .order_by(User.full_name)
            .all()
        )
        return jsonify(
            {
                "active_count": len(users),
                "timestamp": datetime.utcnow(),
                "users": [
                    {
                        "user_id": user.public_id or str(user.id),
                        "role": user.role,
                        "email": user.email,
                    }
                    for user in users
                ],
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


def _fee_account_payload(assignment):
    from models.relational import FeePayment, FeeStructure

    organization_id = assignment.organization_id
    structure = db.session.get(FeeStructure, assignment.fee_structure_id)
    if not structure or structure.organization_id != organization_id:
        return None
    paid = sum(
        (
            payment.amount
            for payment in FeePayment.query.filter_by(
                organization_id=organization_id,
                assignment_id=assignment.id,
            ).all()
        ),
        Decimal("0"),
    )
    payable = max(
        Decimal("0"),
        Decimal(str(structure.amount)) - Decimal(str(assignment.concession_amount)),
    )
    outstanding = max(Decimal("0"), payable - paid)
    if assignment.status == "waived":
        outstanding = Decimal("0")
    return {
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


def _parse_finite_decimal(value, field_name):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{field_name} must be a valid amount")
    if not amount.is_finite():
        raise ValueError(f"{field_name} must be a finite amount")
    if amount.as_tuple().exponent < -2:
        raise ValueError(f"{field_name} must have no more than two decimal places")
    return amount


@manager_bp.route("/finance/fee-structures", methods=["GET", "POST"])
@jwt_required()
@role_required("Manager")
def fee_structures():
    organization_id = getattr(g, "organization_id", None)
    if not organization_id:
        return jsonify({"error": "Manager account has no organization"}), 403
    from models.relational import FeeStructure

    if request.method == "GET":
        items = FeeStructure.query.filter_by(
            organization_id=organization_id,
            is_active=True,
        ).order_by(FeeStructure.name).all()
        return jsonify(
            {
                "fee_structures": [
                    {
                        "id": str(item.id),
                        "name": item.name,
                        "amount": str(item.amount),
                        "due_on": item.due_on.isoformat() if item.due_on else None,
                        "academic_period_id": (
                            str(item.academic_period_id)
                            if item.academic_period_id
                            else None
                        ),
                    }
                    for item in items
                ]
            }
        ), 200

    data = request.get_json(silent=True) or {}
    name = data.get("name")
    try:
        amount = _parse_finite_decimal(data.get("amount"), "Fee amount")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 422
    if not isinstance(name, str) or not name.strip():
        return jsonify({"error": "Fee name is required"}), 422
    if amount < 0:
        return jsonify({"error": "Fee amount cannot be negative"}), 422
    due_on = None
    if data.get("due_on"):
        try:
            due_on = date.fromisoformat(str(data["due_on"]))
        except ValueError:
            return jsonify({"error": "due_on must use YYYY-MM-DD"}), 422
    academic_period_id = None
    if data.get("academic_period_id"):
        try:
            academic_period_id = UUID(str(data["academic_period_id"]))
        except (ValueError, TypeError):
            return jsonify({"error": "Invalid academic_period_id"}), 422
    item = FeeStructure(
        organization_id=organization_id,
        academic_period_id=academic_period_id,
        name=name.strip(),
        amount=amount,
        due_on=due_on,
    )
    db.session.add(item)
    db.session.flush()
    _audit_manager_action(
        "finance.fee_structure_created",
        "fee_structure",
        item.id,
        {"name": item.name, "amount": str(amount)},
    )
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Fee structure creation failed")
        return jsonify({"error": "Fee structure could not be created"}), 500
    return jsonify(
        {
            "status": "ok",
            "fee_structure": {
                "id": str(item.id),
                "name": item.name,
                "amount": str(item.amount),
                "due_on": item.due_on.isoformat() if item.due_on else None,
            },
        }
    ), 201


@manager_bp.route("/finance/assignments", methods=["POST"])
@jwt_required()
@role_required("Manager")
def assign_student_fee():
    from models.relational import FeeStructure, StudentFeeAssignment

    organization_id = getattr(g, "organization_id", None)
    data = request.get_json(silent=True) or {}
    student_id = data.get("student_id")
    fee_structure_id = data.get("fee_structure_id")
    if not student_id or not fee_structure_id:
        return jsonify({"error": "student_id and fee_structure_id are required"}), 422
    student = User.query.filter_by(
        organization_id=organization_id,
        public_id=str(student_id),
        role="Student",
    ).first()
    if not student:
        return jsonify({"error": "Student not found"}), 404
    try:
        structure_uuid = UUID(str(fee_structure_id))
        concession = _parse_finite_decimal(
            data.get("concession_amount", "0"),
            "Concession amount",
        )
    except (ValueError, TypeError) as exc:
        return jsonify({"error": str(exc)}), 422
    if concession < 0:
        return jsonify({"error": "Concession cannot be negative"}), 422
    structure = db.session.get(FeeStructure, structure_uuid)
    if not structure or structure.organization_id != organization_id or not structure.is_active:
        return jsonify({"error": "Fee structure not found"}), 404
    if concession > Decimal(str(structure.amount)):
        return jsonify({"error": "Concession cannot exceed the fee amount"}), 422
    existing = StudentFeeAssignment.query.filter_by(
        organization_id=organization_id,
        student_id=student.id,
        fee_structure_id=structure.id,
    ).first()
    if existing:
        return jsonify({"error": "Fee is already assigned to this student"}), 409
    assignment = StudentFeeAssignment(
        organization_id=organization_id,
        student_id=student.id,
        fee_structure_id=structure.id,
        concession_amount=concession,
        status="pending",
    )
    db.session.add(assignment)
    db.session.flush()
    _audit_manager_action(
        "finance.fee_assigned",
        "student_fee_assignment",
        assignment.id,
        {"student_id": str(student.id), "fee_structure_id": str(structure.id)},
    )
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Fee assignment failed")
        return jsonify({"error": "Fee could not be assigned"}), 500
    return jsonify({"status": "ok", "assignment_id": str(assignment.id)}), 201


@manager_bp.route("/finance/payments", methods=["POST"])
@jwt_required()
@role_required("Manager")
def record_fee_payment():
    from models.relational import FeePayment, FeeStructure, StudentFeeAssignment

    organization_id = getattr(g, "organization_id", None)
    data = request.get_json(silent=True) or {}
    try:
        assignment_uuid = UUID(str(data.get("assignment_id")))
        amount = _parse_finite_decimal(data.get("amount"), "Payment amount")
    except (ValueError, TypeError) as exc:
        return jsonify({"error": str(exc)}), 422
    if amount <= 0:
        return jsonify({"error": "Payment amount must be greater than zero"}), 422
    assignment = db.session.scalars(
        select(StudentFeeAssignment)
        .where(
            StudentFeeAssignment.id == assignment_uuid,
            StudentFeeAssignment.organization_id == organization_id,
        )
        .with_for_update()
    ).first()
    if not assignment or assignment.organization_id != organization_id:
        return jsonify({"error": "Fee assignment not found"}), 404

    idempotency_key = data.get("idempotency_key")
    if idempotency_key is not None:
        if not isinstance(idempotency_key, str) or not idempotency_key.strip():
            return jsonify({"error": "idempotency_key must be a non-empty string"}), 422
        idempotency_key = idempotency_key.strip()
        existing = FeePayment.query.filter_by(
            organization_id=organization_id,
            idempotency_key=idempotency_key,
        ).first()
        if existing:
            return jsonify(
                {
                    "status": "ok",
                    "duplicate": True,
                    "payment_id": str(existing.id),
                    "record_type": "manual",
                    "gateway_confirmed": False,
                }
            ), 200

    reference = (
        str(data["reference"]).strip()
        if isinstance(data.get("reference"), str) and data["reference"].strip()
        else None
    )
    if reference:
        existing_reference = FeePayment.query.filter_by(
            organization_id=organization_id,
            reference=reference,
        ).first()
        if existing_reference:
            return jsonify(
                {
                    "error": "A payment with this reference already exists",
                    "payment_id": str(existing_reference.id),
                }
            ), 409

    structure = db.session.get(FeeStructure, assignment.fee_structure_id)
    if not structure:
        return jsonify({"error": "Fee structure not found"}), 404
    paid = sum(
        (
            payment.amount
            for payment in FeePayment.query.filter_by(
                organization_id=organization_id,
                assignment_id=assignment.id,
            ).all()
        ),
        Decimal("0"),
    )
    payable = max(
        Decimal("0"),
        Decimal(str(structure.amount)) - Decimal(str(assignment.concession_amount)),
    )
    outstanding = max(Decimal("0"), payable - paid)
    if amount > outstanding:
        return jsonify(
            {"error": "Payment exceeds outstanding balance", "outstanding": str(outstanding)}
        ), 422
    method = str(data.get("method", "")).strip().lower()
    if method not in {"cash", "bank_transfer", "cheque", "manual_online"}:
        return jsonify(
            {"error": "method must be cash, bank_transfer, cheque, or manual_online"}
        ), 422
    payment = FeePayment(
        organization_id=organization_id,
        assignment_id=assignment.id,
        student_id=assignment.student_id,
        recorded_by_id=getattr(g, "user_id", None),
        amount=amount,
        method=method,
        reference=reference,
        idempotency_key=idempotency_key,
    )
    db.session.add(payment)
    db.session.flush()
    new_paid = paid + amount
    assignment.status = "paid" if new_paid >= payable else "partial"
    _audit_manager_action(
        "finance.payment_recorded",
        "fee_payment",
        payment.id,
        {
            "assignment_id": str(assignment.id),
            "amount": str(amount),
            "method": method,
            "gateway_confirmed": False,
        },
    )
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        if idempotency_key:
            existing = FeePayment.query.filter_by(
                organization_id=organization_id,
                idempotency_key=idempotency_key,
            ).first()
            if existing:
                return jsonify(
                    {
                        "status": "ok",
                        "duplicate": True,
                        "payment_id": str(existing.id),
                        "record_type": "manual",
                        "gateway_confirmed": False,
                    }
                ), 200
        return jsonify({"error": "Duplicate payment reference"}), 409
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Fee payment recording failed")
        return jsonify({"error": "Payment could not be recorded"}), 500
    return jsonify(
        {
            "status": "ok",
            "payment_id": str(payment.id),
            "record_type": "manual" if method != "manual_online" else "manual_online",
            "gateway_confirmed": False,
        }
    ), 201


@manager_bp.route("/finance/overview", methods=["GET"])
@jwt_required()
@role_required("Manager")
def finance_overview():
    from models.relational import FeePayment, FeeStructure, StudentFeeAssignment

    organization_id = getattr(g, "organization_id", None)
    assignments = StudentFeeAssignment.query.filter_by(
        organization_id=organization_id
    ).all()
    accounts = []
    for assignment in assignments:
        student = db.session.get(User, assignment.student_id)
        payload = _fee_account_payload(assignment)
        if payload:
            payload["student_id"] = student.public_id if student else str(assignment.student_id)
            payload["student_name"] = student.full_name if student else "Unknown"
            accounts.append(payload)
    payments = FeePayment.query.filter_by(organization_id=organization_id).count()
    return jsonify(
        {
            "status": "ok",
            "fee_structures": FeeStructure.query.filter_by(
                organization_id=organization_id,
                is_active=True,
            ).count(),
            "assignments": len(accounts),
            "payment_records": payments,
            "accounts": accounts,
        }
    ), 200


@manager_bp.route("/finance/payments/history", methods=["GET"])
@jwt_required()
@role_required("Manager")
def manager_payment_history():
    from models.relational import FeePayment, FeeStructure, StudentFeeAssignment

    organization_id = getattr(g, "organization_id", None)
    payments = (
        FeePayment.query.filter_by(organization_id=organization_id)
        .order_by(FeePayment.received_at.desc())
        .all()
    )
    result = []
    for payment in payments:
        student = db.session.get(User, payment.student_id)
        assignment = db.session.get(StudentFeeAssignment, payment.assignment_id)
        structure = (
            db.session.get(FeeStructure, assignment.fee_structure_id)
            if assignment
            else None
        )
        result.append(
            {
                "payment_id": str(payment.id),
                "student_id": student.public_id if student else str(payment.student_id),
                "student_name": student.full_name if student else "Unknown",
                "fee_name": structure.name if structure else None,
                "amount": str(payment.amount),
                "method": payment.method,
                "reference": payment.reference,
                "idempotency_key": payment.idempotency_key,
                "received_at": payment.received_at.isoformat(),
                "gateway_confirmed": False,
                "record_type": "manual",
            }
        )
    return jsonify({"status": "ok", "payments": result}), 200


@manager_bp.route("/finance/payments/<payment_id>/receipt", methods=["GET"])
@jwt_required()
@role_required("Manager")
def manager_payment_receipt(payment_id):
    from models.relational import FeePayment, FeeStructure, StudentFeeAssignment

    try:
        payment_uuid = UUID(str(payment_id))
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid payment_id"}), 422
    payment = FeePayment.query.filter_by(
        id=payment_uuid,
        organization_id=getattr(g, "organization_id", None),
    ).first()
    if not payment:
        return jsonify({"error": "Payment not found"}), 404
    student = db.session.get(User, payment.student_id)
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
                "student_id": student.public_id if student else str(payment.student_id),
                "student_name": student.full_name if student else "Unknown",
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


@manager_bp.route("/finance/assignments/<assignment_id>/waive", methods=["POST"])
@jwt_required()
@role_required("Manager")
def waive_student_fee(assignment_id):
    from models.relational import StudentFeeAssignment

    try:
        assignment_uuid = UUID(str(assignment_id))
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid assignment_id"}), 422
    organization_id = getattr(g, "organization_id", None)
    assignment = db.session.scalars(
        select(StudentFeeAssignment)
        .where(
            StudentFeeAssignment.id == assignment_uuid,
            StudentFeeAssignment.organization_id == organization_id,
        )
        .with_for_update()
    ).first()
    if not assignment:
        return jsonify({"error": "Fee assignment not found"}), 404
    data = request.get_json(silent=True) or {}
    reason = data.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        return jsonify({"error": "A waiver reason is required"}), 422
    assignment.status = "waived"
    _audit_manager_action(
        "finance.fee_waived",
        "student_fee_assignment",
        assignment.id,
        {"reason": reason.strip()},
    )
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Fee waiver failed")
        return jsonify({"error": "Fee waiver could not be recorded"}), 500
    return jsonify({"status": "ok", "assignment_id": str(assignment.id), "waived": True}), 200


@manager_bp.route("/finance/concessions", methods=["POST"])
@jwt_required()
@role_required("Manager")
def record_scholarship_concession():
    from models.relational import (
        FeeStructure,
        ScholarshipConcession,
        StudentFeeAssignment,
    )

    organization_id = getattr(g, "organization_id", None)
    data = request.get_json(silent=True) or {}
    try:
        assignment_uuid = UUID(str(data.get("assignment_id")))
        amount = _parse_finite_decimal(data.get("amount"), "Concession amount")
    except (ValueError, TypeError) as exc:
        return jsonify({"error": str(exc)}), 422
    if amount < 0:
        return jsonify({"error": "Concession amount cannot be negative"}), 422
    reason = data.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        return jsonify({"error": "Concession reason is required"}), 422
    assignment = db.session.scalars(
        select(StudentFeeAssignment)
        .where(
            StudentFeeAssignment.id == assignment_uuid,
            StudentFeeAssignment.organization_id == organization_id,
        )
        .with_for_update()
    ).first()
    if not assignment:
        return jsonify({"error": "Fee assignment not found"}), 404
    structure = db.session.get(FeeStructure, assignment.fee_structure_id)
    if not structure or structure.organization_id != organization_id:
        return jsonify({"error": "Fee structure not found"}), 404
    if amount > Decimal(str(structure.amount)):
        return jsonify({"error": "Concession cannot exceed the fee amount"}), 422

    active_total = sum(
        (
            record.amount
            for record in ScholarshipConcession.query.filter_by(
                organization_id=organization_id,
                assignment_id=assignment.id,
                is_active=True,
            ).all()
        ),
        Decimal("0"),
    )
    if active_total + amount > Decimal(str(structure.amount)):
        return jsonify({"error": "Total concessions cannot exceed the fee amount"}), 422
    record = ScholarshipConcession(
        organization_id=organization_id,
        assignment_id=assignment.id,
        student_id=assignment.student_id,
        amount=amount,
        reason=reason.strip(),
        approved_by_id=getattr(g, "user_id", None),
    )
    db.session.add(record)
    db.session.flush()
    assignment.concession_amount = active_total + amount
    _audit_manager_action(
        "finance.concession_recorded",
        "scholarship_concession",
        record.id,
        {
            "assignment_id": str(assignment.id),
            "amount": str(amount),
            "reason": reason.strip(),
        },
    )
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Scholarship concession creation failed")
        return jsonify({"error": "Concession could not be recorded"}), 500
    return jsonify(
        {
            "status": "ok",
            "concession_id": str(record.id),
            "concession_amount": str(assignment.concession_amount),
        }
    ), 201


@manager_bp.route("/finance/installments", methods=["POST"])
@jwt_required()
@role_required("Manager")
def create_fee_installment():
    from models.relational import FeeInstallment, FeeStructure, StudentFeeAssignment

    organization_id = getattr(g, "organization_id", None)
    data = request.get_json(silent=True) or {}
    try:
        assignment_uuid = UUID(str(data.get("assignment_id")))
        amount = _parse_finite_decimal(data.get("amount"), "Installment amount")
    except (ValueError, TypeError) as exc:
        return jsonify({"error": str(exc)}), 422
    if amount <= 0:
        return jsonify({"error": "Installment amount must be greater than zero"}), 422
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        return jsonify({"error": "Installment name is required"}), 422
    assignment = db.session.scalars(
        select(StudentFeeAssignment)
        .where(
            StudentFeeAssignment.id == assignment_uuid,
            StudentFeeAssignment.organization_id == organization_id,
        )
        .with_for_update()
    ).first()
    if not assignment:
        return jsonify({"error": "Fee assignment not found"}), 404
    structure = db.session.get(FeeStructure, assignment.fee_structure_id)
    payable = max(
        Decimal("0"),
        Decimal(str(structure.amount)) - Decimal(str(assignment.concession_amount)),
    )
    existing = sum(
        (
            item.amount
            for item in FeeInstallment.query.filter_by(
                organization_id=organization_id,
                assignment_id=assignment.id,
            ).all()
        ),
        Decimal("0"),
    )
    if existing + amount > payable:
        return jsonify(
            {"error": "Installments cannot exceed the payable balance"}
        ), 422
    due_on = None
    if data.get("due_on"):
        try:
            due_on = date.fromisoformat(str(data["due_on"]))
        except ValueError:
            return jsonify({"error": "due_on must use YYYY-MM-DD"}), 422
    installment = FeeInstallment(
        organization_id=organization_id,
        assignment_id=assignment.id,
        name=name.strip(),
        amount=amount,
        due_on=due_on,
    )
    db.session.add(installment)
    db.session.flush()
    _audit_manager_action(
        "finance.installment_created",
        "fee_installment",
        installment.id,
        {
            "assignment_id": str(assignment.id),
            "amount": str(amount),
            "due_on": due_on.isoformat() if due_on else None,
        },
    )
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Fee installment creation failed")
        return jsonify({"error": "Installment could not be created"}), 500
    return jsonify(
        {
            "status": "ok",
            "installment_id": str(installment.id),
        }
    ), 201


# ------------------------------
# 9️⃣ DATA BACKUP
# ------------------------------
@manager_bp.route("/backup", methods=["GET"])
@jwt_required()
@role_required("Manager")
def backup_data():
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        fmt = request.args.get("format", "dump").lower()
        if fmt == "files":
            try:
                from services.postgres_backup import (
                    apply_backup_retention,
                    create_file_backup,
                )

                backup = create_file_backup()
                apply_backup_retention()
                return send_file(
                    backup.file_path,
                    as_attachment=True,
                    download_name=os.path.basename(backup.file_path),
                    mimetype="application/octet-stream",
                )
            except Exception:
                current_app.logger.exception("Uploaded-file backup creation failed")
                return jsonify({"error": "Uploaded-file backup creation failed"}), 500
        if fmt not in {"dump", "custom"}:
            return jsonify(
                {"error": "Supported backup formats are dump and files"}
            ), 400
        try:
            from services.postgres_backup import (
                apply_backup_retention,
                create_postgres_backup,
            )

            backup = create_postgres_backup()
            apply_backup_retention()
            return send_file(
                backup.file_path,
                as_attachment=True,
                download_name="edunexus-backup.dump",
                mimetype="application/octet-stream",
            )
        except Exception:
            current_app.logger.exception("PostgreSQL backup creation failed")
            return jsonify({"error": "PostgreSQL backup creation failed"}), 500
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@manager_bp.route("/backup/config", methods=["GET"])
@jwt_required()
@role_required("Manager")
def backup_config():
    return jsonify(
        {
            "backend": "postgres",
            "formats": ["dump", "files"],
            "restore_enabled": bool(current_app.config.get("DATABASE_RESTORE_URL")),
        }
    ), 200


@manager_bp.route("/backup/history", methods=["GET"])
@jwt_required()
@role_required("Manager")
def backup_history():
    if current_app.config.get("DATABASE_BACKEND") != "postgres":
        return jsonify({"error": "PostgreSQL backup history is unavailable"}), 501
    records = (
        BackupRecord.query.order_by(BackupRecord.created_at.desc())
        .limit(100)
        .all()
    )
    return jsonify(
        {
            "backups": [
                {
                    "id": str(record.id),
                    "type": record.backup_type,
                    "status": record.status,
                    "file_name": (
                        os.path.basename(record.file_path)
                        if record.file_path
                        else None
                    ),
                    "size_bytes": record.size_bytes,
                    "error": record.error_message,
                    "created_at": record.created_at.isoformat()
                    if record.created_at
                    else None,
                }
                for record in records
            ]
        }
    ), 200


# ------------------------------
#  restore-backup
# ------------------------------
@manager_bp.route("/restore-backup", methods=["POST"])
@jwt_required()
@role_required("Manager")
def restore_backup():
    request.max_content_length = current_app.config.get(
        "POSTGRES_RESTORE_MAX_BYTES",
        1024 * 1024 * 1024,
    )
    file = request.files.get("file")
    confirm_phrase = request.form.get("confirm_phrase")

    if not confirm_phrase or confirm_phrase.strip() != "RESTORE_EDUNEXUS":
        return jsonify({"error": "Invalid confirmation phrase"}), 400

    if not file:
        return jsonify({"error": "Backup file required"}), 400

    target_url = current_app.config.get("DATABASE_RESTORE_URL")
    if not target_url:
        return jsonify(
            {
                "error": (
                    "Restore is disabled until DATABASE_RESTORE_URL points to "
                    "a separate staging database."
                )
            }
        ), 503
    if not file.filename or not file.filename.lower().endswith(".dump"):
        return jsonify(
            {"error": "PostgreSQL restore requires a validated .dump backup"}
        ), 400
    if (
        file.content_length
        and file.content_length
        > current_app.config.get("POSTGRES_RESTORE_MAX_BYTES", 1024 * 1024 * 1024)
    ):
        return jsonify({"error": "File too large"}), 400

    import os
    import tempfile

    record = BackupRecord(
        organization_id=getattr(g, "organization_id", None),
        backup_type="postgresql-restore",
        status="started",
        created_by_id=getattr(g, "user_id", None),
    )
    db.session.add(record)
    db.session.commit()
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix="edunexus-restore-",
            suffix=".dump",
            dir=current_app.instance_path,
            delete=False,
        ) as temporary:
            temporary_path = temporary.name
            file.save(temporary)
        record.file_path = "uploaded backup"
        record.size_bytes = os.path.getsize(temporary_path)
        from services.postgres_backup import restore_postgres_backup

        restore_postgres_backup(temporary_path, target_url)
        record.status = "completed"
        db.session.commit()
        return jsonify(
            {
                "status": "ok",
                "message": "Backup restored to the configured staging database.",
            }
        ), 200
    except ValueError as error:
        db.session.rollback()
        record.status = "failed"
        record.error_message = str(error)[:2000]
        db.session.commit()
        return jsonify({"error": str(error)}), 400
    except Exception:
        db.session.rollback()
        record.status = "failed"
        record.error_message = "PostgreSQL staging restore failed"
        db.session.commit()
        current_app.logger.exception("PostgreSQL staging restore failed")
        return jsonify({"error": "PostgreSQL staging restore failed"}), 500
    finally:
        if temporary_path and os.path.exists(temporary_path):
            os.unlink(temporary_path)


@manager_bp.route("/restore-files", methods=["POST"])
@jwt_required()
@role_required("Manager")
def restore_files():
    request.max_content_length = current_app.config.get(
        "POSTGRES_RESTORE_MAX_BYTES",
        1024 * 1024 * 1024,
    )
    file = request.files.get("file")
    target_directory = current_app.config.get("FILE_RESTORE_DIRECTORY")
    if not target_directory:
        return jsonify(
            {"error": "FILE_RESTORE_DIRECTORY must point to a separate staging path"}
        ), 503
    if request.form.get("confirm_phrase", "").strip() != "RESTORE_EDUNEXUS_FILES":
        return jsonify({"error": "Invalid confirmation phrase"}), 400
    if not file or not file.filename:
        return jsonify({"error": "File backup required"}), 400
    if not file.filename.lower().endswith((".tar", ".tar.enc")):
        return jsonify({"error": "File restore requires a tar archive"}), 400

    import tempfile
    from services.postgres_backup import restore_file_backup

    record = BackupRecord(
        organization_id=getattr(g, "organization_id", None),
        backup_type="uploaded-files-restore",
        status="started",
        created_by_id=getattr(g, "user_id", None),
    )
    db.session.add(record)
    db.session.commit()
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix="edunexus-files-restore-",
            suffix=".tar.enc" if file.filename.lower().endswith(".enc") else ".tar",
            dir=current_app.instance_path,
            delete=False,
        ) as temporary:
            temporary_path = temporary.name
            file.save(temporary)
        record.size_bytes = os.path.getsize(temporary_path)
        restored_path = restore_file_backup(temporary_path, target_directory)
        record.file_path = str(restored_path)
        record.status = "completed"
        db.session.commit()
        return jsonify(
            {
                "status": "ok",
                "message": "Uploaded files restored to the configured staging directory.",
            }
        ), 200
    except ValueError as error:
        db.session.rollback()
        record.status = "failed"
        record.error_message = str(error)[:2000]
        db.session.commit()
        return jsonify({"error": str(error)}), 400
    except Exception:
        db.session.rollback()
        record.status = "failed"
        record.error_message = "Uploaded-file staging restore failed"
        db.session.commit()
        current_app.logger.exception("Uploaded-file staging restore failed")
        return jsonify({"error": "Uploaded-file staging restore failed"}), 500
    finally:
        if temporary_path and os.path.exists(temporary_path):
            os.unlink(temporary_path)


# ------------------------------
#  SET BACKUP SCHEDULE
# ------------------------------
@manager_bp.route("/backup/schedule", methods=["POST"])
@jwt_required()
@role_required("Manager")
def set_backup_schedule():
    data = request.get_json() or {}

    frequency = data.get("frequency")  # daily / weekly
    time = data.get("time")  # HH:MM

    if frequency not in ["daily", "weekly"]:
        return jsonify({"error": "Invalid frequency"}), 400
    try:
        datetime.strptime(time, "%H:%M")
    except (TypeError, ValueError):
        return jsonify({"error": "time must use HH:MM format"}), 400

    app = current_app._get_current_object()
    if app.config.get("TESTING"):
        return jsonify({"error": "Backup scheduling is disabled in testing"}), 400
    if app.config.get("DATABASE_BACKEND") == "postgres":
        setting = SystemSetting.query.filter_by(
            organization_id=None,
            key="backup_schedule",
        ).first()
        settings_value = {
            "enabled": True,
            "frequency": frequency,
            "time": time,
        }
        if setting is None:
            setting = SystemSetting(
                organization_id=None,
                key="backup_schedule",
                value=settings_value,
                description="Automated PostgreSQL backup schedule",
            )
            db.session.add(setting)
        else:
            setting.value = settings_value
        try:
            schedule_backup(app, frequency, time, app.config["BACKUP_JOB"])
            db.session.commit()
        except (KeyError, ValueError):
            db.session.rollback()
            current_app.logger.exception(
                "Unable to configure PostgreSQL backup schedule"
            )
            return jsonify({"error": "Unable to configure backup schedule"}), 500
        return jsonify({"status": "ok"}), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# ------------------------------
#  SET BACKUP SCHEDULE
# ------------------------------
@manager_bp.route("/backup/schedule", methods=["GET"])
@jwt_required()
@role_required("Manager")
def get_backup_schedule():
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        setting = SystemSetting.query.filter_by(
            organization_id=None,
            key="backup_schedule",
        ).first()
        if setting:
            return jsonify({"settings": setting.value}), 200
        return jsonify(
            {
                "settings": {
                    "enabled": current_app.config.get("AUTO_BACKUP_ENABLED", False),
                    "frequency": "daily",
                    "time": "00:00",
                }
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@manager_bp.route("/profile", methods=["GET"])
@jwt_required()
@role_required("Manager")
def manager_profile():
    if _postgres_enabled():
        user = db.session.get(User, getattr(g, "user_id", None))
        if not user:
            return jsonify({"error": "User not found"}), 404
        return jsonify(
            {
                "user": {
                    "user_id": user.public_id or str(user.id),
                    "full_name": user.full_name,
                    "email": user.email,
                    "role": user.role,
                    "is_active": user.is_active,
                    "organization_id": (
                        str(user.organization_id) if user.organization_id else None
                    ),
                }
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@manager_bp.route("/role-distribution", methods=["GET"])
@jwt_required()
@role_required("Manager")
def role_distribution():
    roles = ["Admin", "Manager", "Teacher", "Student", "Librarian"]
    if _postgres_enabled():
        users = User.query.filter_by(
            organization_id=getattr(g, "organization_id", None)
        )
        return jsonify(
            {
                "status": "ok",
                "roles": {
                    role.lower(): users.filter_by(role=role).count()
                    for role in roles
                },
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@manager_bp.route("/student-distribution", methods=["GET"])
@jwt_required()
@role_required("Manager")
def student_distribution():
    if _postgres_enabled():
        organization_id = getattr(g, "organization_id", None)
        departments = (
            OrganizationalUnit.query.filter_by(
                organization_id=organization_id,
                unit_type="department",
                is_active=True,
            )
            .order_by(OrganizationalUnit.name)
            .all()
        )
        output = {
            department.name: User.query.filter_by(
                organization_id=organization_id,
                role="Student",
                department_id=department.id,
            ).count()
            for department in departments
        }
        return jsonify({"status": "ok", "distribution": output}), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# ----------------------------------------------
#  🔥 DELETE DEPARTMENT (NEW)
# ----------------------------------------------
@manager_bp.route("/delete-department", methods=["DELETE"])
@jwt_required()
@role_required("Manager")
def delete_department():
    data = request.get_json(silent=True) or {}
    department_key = data.get("department_key")

    if not department_key:
        return jsonify({"msg": "department_key is required"}), 422
    if _postgres_enabled():
        department = _department_query(department_key).first()
        if not department:
            return jsonify({"msg": "Department not found"}), 404
        periods = AcademicPeriod.query.filter_by(
            organization_id=department.organization_id,
            department_id=department.id,
        ).all()
        try:
            for period in periods:
                db.session.delete(period)
            db.session.delete(department)
            _audit_manager_action(
                "department.deleted",
                "organizational_unit",
                department.id,
                {"department_key": department_key},
            )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify(
                {"error": "Department is in use and cannot be deleted"}
            ), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL department deletion failed")
            return jsonify({"error": "Department deletion failed"}), 500
        return jsonify(
            {"status": "ok", "msg": "Department deleted successfully"}
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@manager_bp.route("/years-sems/<department_key>", methods=["GET"])
@jwt_required()
@role_required("Manager")
def get_years_sems(department_key):
    if not department_key:
        return jsonify({"error": "Department key is required"}), 400
    if _postgres_enabled():
        department = _department_query(department_key).first()
        if not department:
            return jsonify({"error": "Department not found"}), 404
        periods = (
            AcademicPeriod.query.filter_by(
                organization_id=department.organization_id,
                department_id=department.id,
            )
            .order_by(AcademicPeriod.name)
            .all()
        )
        return jsonify(
            {
                "department_key": department.code,
                "department_name": department.name,
                "years": [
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
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@manager_bp.route("/year-sem", methods=["PUT"])
@jwt_required()
@role_required("Manager")
def update_year_sem():
    data = request.get_json() or {}

    doc_id = data.get("id")
    doc_type = data.get("type")

    if not doc_id or doc_type not in ["year", "sem"]:
        return jsonify({"error": "Valid 'id' and 'type' are required"}), 400

    if _postgres_enabled():
        from uuid import UUID

        try:
            period_id = UUID(str(doc_id))
        except ValueError:
            return jsonify({"error": "Invalid Year/Sem ID format"}), 400
        period = AcademicPeriod.query.filter_by(
            id=period_id,
            organization_id=getattr(g, "organization_id", None),
            period_type=doc_type,
        ).first()
        if not period:
            return jsonify({"error": "Year/Sem not found"}), 404
        updated_fields = {}
        if "name" in data:
            name = data["name"]
            if not isinstance(name, str) or not name.strip():
                return jsonify({"error": "A valid name is required"}), 422
            period.name = name.strip()
            updated_fields["name"] = period.name
        if doc_type == "year":
            configuration = dict(period.configuration or {})
            for key in ("start_month", "end_month"):
                if key in data:
                    configuration[key] = data[key]
                    updated_fields[key] = data[key]
            period.configuration = configuration
        if not updated_fields:
            return jsonify({"error": "No valid fields to update"}), 400
        try:
            _audit_manager_action(
                "academic_period.updated",
                "academic_period",
                period.id,
                {"updated_fields": list(updated_fields)},
            )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"error": "Year/Semester name already exists"}), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL academic period update failed")
            return jsonify({"error": "Year/Semester update failed"}), 500
        return jsonify(
            {"message": "Updated successfully", "updated_fields": updated_fields}
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@manager_bp.route("/year-sem", methods=["DELETE"])
@jwt_required()
@role_required("Manager")
def delete_year_sem():
    data = request.get_json(silent=True) or {}
    doc_id = data.get("id")
    doc_type = data.get("type")  # "year" or "sem"

    if not doc_id or doc_type not in ["year", "sem"]:
        return jsonify({"error": "Valid id and type required"}), 400
    if _postgres_enabled():
        from uuid import UUID

        try:
            period_id = UUID(str(doc_id))
        except ValueError:
            return jsonify({"error": "Invalid Year/Sem ID format"}), 400
        period = AcademicPeriod.query.filter_by(
            id=period_id,
            organization_id=getattr(g, "organization_id", None),
            period_type=doc_type,
        ).first()
        if not period:
            return jsonify({"error": "Document not found"}), 404
        try:
            db.session.delete(period)
            _audit_manager_action(
                "academic_period.deleted",
                "academic_period",
                period.id,
            )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify(
                {"error": "Academic period is in use and cannot be deleted"}
            ), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL academic period deletion failed")
            return jsonify({"error": "Academic period deletion failed"}), 500
        return jsonify({"message": "Deleted successfully"}), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# ------------------------------
# 🔁 UPDATE DEPARTMENT
# ------------------------------
@manager_bp.route("/update-department", methods=["PUT"])
@jwt_required()
@role_required("Manager")
def update_department():
    data = request.get_json(silent=True) or {}

    department_key = data.get("department_key")
    name = data.get("name")
    description = data.get("description", "")

    if not department_key or not name:
        return jsonify({"msg": "department_key and name are required"}), 422
    if _postgres_enabled():
        department = _department_query(department_key).first()
        if not department:
            return jsonify({"msg": "Department not found"}), 404
        if not isinstance(name, str) or not name.strip():
            return jsonify({"msg": "A valid department name is required"}), 422
        duplicate = OrganizationalUnit.query.filter(
            OrganizationalUnit.organization_id == department.organization_id,
            OrganizationalUnit.unit_type == "department",
            OrganizationalUnit.id != department.id,
            func.lower(OrganizationalUnit.name) == name.strip().lower(),
        ).first()
        if duplicate:
            return jsonify({"error": "Department already exists"}), 409
        settings = dict(department.settings or {})
        settings["description"] = (
            description.strip() if isinstance(description, str) else ""
        )
        department.name = name.strip()
        department.settings = settings
        try:
            _audit_manager_action(
                "department.updated",
                "organizational_unit",
                department.id,
            )
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL department update failed")
            return jsonify({"error": "Department update failed"}), 500
        return jsonify(
            {"status": "ok", "msg": "Department updated successfully"}
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# ===============================
# GET ALL ADMINS (FINAL CLEAN API)
# ===============================
@manager_bp.route("/admins", methods=["GET"])
@jwt_required()
@role_required("Manager")
def get_admins():
    if _postgres_enabled():
        admins = (
            User.query.filter_by(
                organization_id=getattr(g, "organization_id", None),
                role="Admin",
            )
            .order_by(User.full_name)
            .all()
        )
        departments = {
            department.id: department
            for department in OrganizationalUnit.query.filter_by(
                organization_id=getattr(g, "organization_id", None),
                unit_type="department",
            ).all()
        }
        return jsonify(
            {
                "status": "ok",
                "admins": [
                    {
                        "id": admin.public_id or str(admin.id),
                        "name": admin.full_name,
                        "email": admin.email,
                        "role": admin.role,
                        "is_active": admin.is_active,
                        "department_key": (
                            departments[admin.department_id].code
                            if admin.department_id in departments
                            else None
                        ),
                        "department_name": (
                            departments[admin.department_id].name
                            if admin.department_id in departments
                            else None
                        ),
                    }
                    for admin in admins
                ],
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# =================================
# CREATE ADMIN (MANAGER ONLY)
# =================================
@manager_bp.route("/create-admin", methods=["POST"])
@jwt_required()
@role_required("Manager")
def create_admin():
    data = request.get_json(force=True, silent=True)
    if not data:
        return jsonify({"error": "Invalid JSON payload"}), 400

    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    if "password" in data:
        return jsonify(
            {"error": "The account holder sets their password through the activation email"}
        ), 422

    # -----------------------------
    # Validations
    # -----------------------------
    if not full_name:
        return jsonify({"error": "Full name is required"}), 422

    if not email:
        return jsonify({"error": "Email is required"}), 422

    if _postgres_enabled():
        organization_id = getattr(g, "organization_id", None)
        if not organization_id:
            return jsonify({"error": "Manager account has no organization"}), 403
        if User.query.filter_by(
            organization_id=organization_id,
            email=email,
        ).first():
            return jsonify({"error": "Email already exists"}), 409
        user_id = "ADM" + "".join(random.choices(string.digits, k=6))
        while User.query.filter_by(
            organization_id=organization_id,
            public_id=user_id,
        ).first():
            user_id = "ADM" + "".join(random.choices(string.digits, k=6))
        hashed = bcrypt.generate_password_hash(secrets.token_urlsafe(48))
        if isinstance(hashed, bytes):
            hashed = hashed.decode("utf-8")
        admin = User(
            organization_id=organization_id,
            public_id=user_id,
            full_name=full_name,
            email=email,
            password_hash=hashed,
            role="Admin",
            is_active=False,
        )
        try:
            db.session.add(admin)
            db.session.flush()
            _audit_manager_action("user.admin_created", "user", admin.id)
            activation_token = issue_activation_token(admin)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"error": "Email already exists"}), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL admin creation failed")
            return jsonify({"error": "Admin creation failed"}), 500
        email_sent = deliver_account_activation(admin, activation_token)
        response = jsonify(
            {
                "status": "ok",
                "message": (
                    "Admin created; activation email sent."
                    if email_sent
                    else "Admin created, but activation email delivery failed. "
                    "Request another activation email after SMTP is available."
                ),
                "account_created": True,
                "activation_email_sent": email_sent,
                "admin": {
                    "id": user_id,
                    "full_name": full_name,
                    "email": email,
                    "role": "Admin",
                    "is_active": False,
                },
            }
        )
        return response, 201 if email_sent else 503
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@manager_bp.route("/create-librarian", methods=["POST"])
@jwt_required()
@role_required("Manager")
def create_librarian():
    data = request.get_json(silent=True) or {}
    full_name = data.get("full_name")
    email = data.get("email")
    if (
        not isinstance(full_name, str)
        or not full_name.strip()
        or not isinstance(email, str)
        or not email.strip()
        or "password" in data
    ):
        return jsonify(
            {"error": "A name and email are required; the account holder sets their password on activation"}
        ), 422

    organization_id = getattr(g, "organization_id", None)
    if not organization_id:
        return jsonify({"error": "Manager account has no organization"}), 403
    email = email.strip().lower()
    if User.query.filter_by(organization_id=organization_id, email=email).first():
        return jsonify({"error": "Email already exists"}), 409

    department = None
    department_key = data.get("department_key")
    if department_key:
        department = OrganizationalUnit.query.filter_by(
            organization_id=organization_id,
            unit_type="department",
            code=department_key,
            is_active=True,
        ).first()
        if department is None:
            return jsonify({"error": "Department not found"}), 404

    public_id = "LIB" + "".join(random.choices(string.digits, k=6))
    while User.query.filter_by(
        organization_id=organization_id,
        public_id=public_id,
    ).first():
        public_id = "LIB" + "".join(random.choices(string.digits, k=6))
    password_hash = bcrypt.generate_password_hash(secrets.token_urlsafe(48))
    if isinstance(password_hash, bytes):
        password_hash = password_hash.decode("utf-8")
    librarian = User(
        organization_id=organization_id,
        department_id=department.id if department else None,
        public_id=public_id,
        full_name=full_name.strip(),
        email=email,
        password_hash=password_hash,
        role="Librarian",
        is_active=False,
    )
    try:
        db.session.add(librarian)
        db.session.flush()
        _audit_manager_action("user.librarian_created", "user", librarian.id)
        activation_token = issue_activation_token(librarian)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Email already exists"}), 409
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Librarian account creation failed")
        return jsonify({"error": "Librarian could not be created"}), 500
    email_sent = deliver_account_activation(librarian, activation_token)
    response = jsonify(
        {
            "status": "ok",
            "account_created": True,
            "activation_email_sent": email_sent,
            "librarian": {
                "id": public_id,
                "full_name": librarian.full_name,
                "email": librarian.email,
                "role": librarian.role,
                "is_active": librarian.is_active,
            },
        }
    )
    return response, 201 if email_sent else 503


# ==========================================
# REMOVE ADMIN ASSIGNMENT (MANAGER ONLY)
# ==========================================
@manager_bp.route("/remove-admin-assignment", methods=["POST"])
@jwt_required()
@role_required("Manager")
def remove_admin_assignment():
    data = request.get_json(force=True, silent=True)
    if not data:
        return jsonify({"error": "Invalid JSON payload"}), 400

    admin_id = data.get("admin_id")
    if not admin_id:
        return jsonify({"error": "admin_id is required"}), 422
    if _postgres_enabled():
        admin = User.query.filter_by(
            organization_id=getattr(g, "organization_id", None),
            public_id=str(admin_id),
            role="Admin",
        ).first()
        if not admin:
            return jsonify({"error": "Invalid admin_id"}), 404
        if admin.department_id is None:
            return jsonify(
                {"status": "ok", "message": "Admin was not assigned to any department"}
            ), 200
        admin.department_id = None
        try:
            _audit_manager_action(
                "admin.department_assignment_removed",
                "user",
                admin.id,
            )
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL admin assignment removal failed")
            return jsonify({"error": "Admin assignment removal failed"}), 500
        return jsonify(
            {"status": "ok", "message": "Admin assignment removed successfully"}
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# =================================
# UPDATE ADMIN DETAILS
# =================================
@manager_bp.route("/update-admin", methods=["PUT"])
@jwt_required()
@role_required("Manager")
def update_admin():
    data = request.get_json(force=True, silent=True)
    if not data:
        return jsonify({"error": "Invalid JSON payload"}), 400

    admin_id = data.get("admin_id")
    full_name = data.get("full_name")
    email = data.get("email")

    if not admin_id:
        return jsonify({"error": "admin_id is required"}), 422
    if _postgres_enabled():
        admin = User.query.filter_by(
            organization_id=getattr(g, "organization_id", None),
            public_id=str(admin_id),
            role="Admin",
        ).first()
        if not admin:
            return jsonify({"error": "Admin not found"}), 404
        updated_fields = {}
        if full_name:
            if not isinstance(full_name, str) or not full_name.strip():
                return jsonify({"error": "Full name must be valid"}), 422
            admin.full_name = full_name.strip()
            updated_fields["full_name"] = admin.full_name
        if email:
            if not isinstance(email, str) or "@" not in email:
                return jsonify({"error": "Email must be valid"}), 422
            email = email.strip().lower()
            existing = User.query.filter(
                User.organization_id == admin.organization_id,
                User.email == email,
                User.id != admin.id,
            ).first()
            if existing:
                return jsonify({"error": "Email already in use"}), 409
            admin.email = email
            updated_fields["email"] = email
        if not updated_fields:
            return jsonify({"error": "No valid fields to update"}), 400
        try:
            _audit_manager_action(
                "user.admin_updated",
                "user",
                admin.id,
                {"updated_fields": list(updated_fields)},
            )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"error": "Email already in use"}), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL admin update failed")
            return jsonify({"error": "Admin update failed"}), 500
        return jsonify(
            {"status": "ok", "message": "Admin updated successfully"}
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


# =================================
# ENABLE / DISABLE ADMIN
# =================================
@manager_bp.route("/toggle-admin-status", methods=["POST"])
@jwt_required()
@role_required("Manager")
def toggle_admin_status():
    data = request.get_json(force=True, silent=True)
    if not data:
        return jsonify({"error": "Invalid JSON payload"}), 400

    admin_id = data.get("admin_id")
    active = data.get("active")

    if admin_id is None or active is None:
        return jsonify({"error": "admin_id and active status required"}), 422
    if _postgres_enabled():
        admin = User.query.filter_by(
            organization_id=getattr(g, "organization_id", None),
            public_id=str(admin_id),
            role="Admin",
        ).first()
        if not admin:
            return jsonify({"error": "Admin not found"}), 404
        admin.is_active = bool(active)
        try:
            _audit_manager_action(
                "user.admin_status_changed",
                "user",
                admin.id,
                {"is_active": admin.is_active},
            )
            if not admin.is_active:
                revoke_user_sessions(admin.id)
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL admin status update failed")
            return jsonify({"error": "Admin status update failed"}), 500
        return jsonify(
            {
                "status": "ok",
                "message": f"Admin {'enabled' if admin.is_active else 'disabled'} successfully",
            }
        ), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


@manager_bp.route("/change-admin-password", methods=["POST"])
@jwt_required()
@role_required("Manager")
def change_admin_password():
    data = request.get_json(silent=True) or {}
    admin_id = data.get("admin_id")
    password = data.get("password")

    if not admin_id or not password:
        return jsonify({"error": "Invalid data"}), 400
    if _postgres_enabled():
        if len(password) < 8:
            return jsonify({"error": "Password must be at least 8 characters"}), 422
        admin = User.query.filter_by(
            organization_id=getattr(g, "organization_id", None),
            public_id=str(admin_id),
            role="Admin",
        ).first()
        if not admin:
            return jsonify({"error": "Admin not found"}), 404
        hashed = bcrypt.generate_password_hash(password)
        admin.password_hash = (
            hashed.decode("utf-8") if isinstance(hashed, bytes) else hashed
        )
        try:
            revoke_user_sessions(admin.id)
            _audit_manager_action("user.admin_password_changed", "user", admin.id)
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL admin password change failed")
            return jsonify({"error": "Admin password change failed"}), 500
        return jsonify({"status": "ok"}), 200
    return jsonify({"error": "PostgreSQL backend is unavailable"}), 503


def report_header():
    return {
        "system": "EduNexus",
        "generated_at": datetime.utcnow().strftime("%d %b %Y, %H:%M UTC"),
        "generated_by": "Manager",
    }
