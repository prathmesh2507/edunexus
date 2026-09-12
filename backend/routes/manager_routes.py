from flask import Blueprint, request, jsonify, send_file, current_app, g
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from bson import json_util
from extensions import bcrypt, db, mongo
from models.relational import (
    AcademicPeriod,
    AuditEvent,
    BackupRecord,
    OrganizationalUnit,
    SystemSetting,
    User,
)
from middleware.auth_middleware import role_required
from datetime import datetime
from bson import ObjectId
import random, string, io, json, os
from bson.errors import InvalidId
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from docx import Document
from openpyxl import Workbook
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib import colors
from utils.backup_scheduler import schedule_backup
from services.auth_service import revoke_user_sessions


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


def generate_backup():
    excluded = {"sessions", "refresh_tokens", "backups", "safety_backups"}
    collections = [
        name for name in mongo.db.list_collection_names()
        if not name.startswith("system.") and name not in excluded
    ]
    return {
        name: list(mongo.db[name].find({}))
        for name in collections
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

    existing = mongo.db.departments.find_one({"name": name})
    if existing:
        return jsonify({"msg": "Department already exists"}), 400

    department_key = generate_department_key(name)
    department = {
        "name": name.strip(),
        "description": description.strip(),
        "department_key": department_key,
        "created_at": datetime.utcnow(),
    }

    mongo.db.departments.insert_one(department)
    mongo.db.logs.insert_one(
        {
            "action": "Department Created",
            "name": name,
            "by": "Manager",
            "timestamp": datetime.utcnow(),
        }
    )

    return (
        jsonify(
            {
                "status": "ok",
                "msg": "Department created successfully",
                "department_key": department_key,
            }
        ),
        201,
    )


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
    departments = list(mongo.db.departments.find({}, {"_id": 0}))
    return jsonify({"departments": departments}), 200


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

    admin = mongo.db.users.find_one({"user_id": admin_id, "role": "Admin"})
    if not admin:
        return jsonify({"msg": "Invalid admin_id or not an Admin"}), 404

    department = mongo.db.departments.find_one({"department_key": department_key})
    if not department:
        return jsonify({"msg": "Invalid department_key"}), 404

    mongo.db.departments.update_one(
        {"department_key": department_key}, {"$set": {"assigned_admin": admin_id}}
    )
    
    mongo.db.users.update_one(
    {"user_id": admin_id},
    {"$set": {"department_key": department_key}}
)

    mongo.db.logs.insert_one(
        {
            "action": "Admin Assigned",
            "admin_id": admin_id,
            "department_key": department_key,
            "by": "Manager",
            "timestamp": datetime.utcnow(),
        }
    )

    return (
        jsonify(
            {
                "status": "ok",
                "msg": f'Admin {admin_id} assigned to {department["name"]}',
            }
        ),
        200,
    )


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

    department = mongo.db.departments.find_one({"department_key": department_key})
    if not department:
        return jsonify({"msg": "Invalid department_key"}), 404

    year_sem = {
        "department_key": department_key,
        "name": name,
        "type": type_,
        "start_month": start_month,
        "end_month": end_month,
        "created_at": datetime.utcnow(),
    }

    mongo.db.years_sems.insert_one(year_sem)
    mongo.db.logs.insert_one(
        {
            "action": f"{type_.capitalize()} Created",
            "name": name,
            "department_key": department_key,
            "by": "Manager",
            "timestamp": datetime.utcnow(),
        }
    )

    return (
        jsonify(
            {
                "status": "ok",
                "msg": f'{type_.capitalize()} "{name}" created under {department["name"]}',
                "data": year_sem,
            }
        ),
        201,
    )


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

    users = list(mongo.db.users.find({"role": role}, {"_id": 0, "password": 0}))
    return jsonify({"count": len(users), "users": users}), 200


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
        users = User.query.filter_by(organization_id=organization_id)
        stats = {
            "total_departments": OrganizationalUnit.query.filter_by(
                organization_id=organization_id,
                unit_type="department",
                is_active=True,
            ).count(),
            "total_users": users.count(),
            "admins": users.filter_by(role="Admin").count(),
            "teachers": users.filter_by(role="Teacher").count(),
            "students": users.filter_by(role="Student").count(),
            "librarians": users.filter_by(role="Librarian").count(),
        }
        return jsonify({"status": "ok", "stats": stats}), 200

    total_departments = mongo.db.departments.count_documents({})
    total_users = mongo.db.users.count_documents({})
    total_admins = mongo.db.users.count_documents({"role": "Admin"})
    total_teachers = mongo.db.users.count_documents({"role": "Teacher"})
    total_students = mongo.db.users.count_documents({"role": "Student"})
    total_librarians = mongo.db.users.count_documents({"role": "Librarian"})

    stats = {
        "total_departments": total_departments,
        "total_users": total_users,
        "admins": total_admins,
        "teachers": total_teachers,
        "students": total_students,
        "librarians": total_librarians,
    }

    return jsonify({"status": "ok", "stats": stats}), 200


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
    logs = list(mongo.db.logs.find({}, {"_id": 0}).sort("timestamp", -1).limit(25))
    return jsonify({"logs": logs}), 200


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

    active_users = list(
        mongo.db.users.find({}, {"_id": 0, "user_id": 1, "role": 1, "email": 1})
    )
    return (
        jsonify(
            {
                "active_count": len(active_users),
                "timestamp": datetime.utcnow(),
                "users": active_users,
            }
        ),
        200,
    )


# ------------------------------
# 9️⃣ DATA BACKUP
# ------------------------------
@manager_bp.route("/backup", methods=["GET"])
@jwt_required()
@role_required("Manager")
def backup_data():
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        fmt = request.args.get("format", "dump").lower()
        if fmt not in {"dump", "custom"}:
            return jsonify(
                {"error": "PostgreSQL database backups require format=dump"}
            ), 400
        try:
            from services.postgres_backup import create_postgres_backup

            backup = create_postgres_backup()
            return send_file(
                backup.file_path,
                as_attachment=True,
                download_name="edunexus-backup.dump",
                mimetype="application/octet-stream",
            )
        except Exception:
            current_app.logger.exception("PostgreSQL backup creation failed")
            return jsonify({"error": "PostgreSQL backup creation failed"}), 500

    fmt = request.args.get("format", "json").lower()
    backup = generate_backup()

    mongo.db.logs.insert_one(
        {
            "action": f"Backup downloaded ({fmt})",
            "by": "Manager",
            "timestamp": datetime.utcnow(),
        }
    )

    # -------------------------
    # JSON BACKUP (FULL DATA)
    # -------------------------
    if fmt == "json":
        buffer = io.BytesIO(json_util.dumps(backup, indent=4).encode("utf-8"))
        return send_file(
            buffer,
            as_attachment=True,
            download_name="backup.json",
            mimetype="application/json",
        )

    # =========================================================
    # 🔥 FIX 2: CLEAN LOGS FOR VISUAL EXPORTS
    # =========================================================
    cleaned_backup = {}

    for section, records in backup.items():
        if section == "logs":
            cleaned_records = []
            for r in records:
                r = dict(r)
                r.pop("info", None)
                r.pop("updated_fields", None)
                cleaned_records.append(r)
            cleaned_backup[section] = cleaned_records
        else:
            cleaned_backup[section] = records

    # -------------------------
    # PDF BACKUP
    # -------------------------
    if fmt == "pdf":
        buffer = io.BytesIO()

        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=30,
            leftMargin=30,
            topMargin=60,
            bottomMargin=40,
        )

        styles = getSampleStyleSheet()
        elements = []
        header = report_header()

        elements.append(
            Paragraph(
                f"<b>{header['system']} – System Backup Report</b>",
                styles["Title"],
            )
        )
        elements.append(Spacer(1, 12))

        elements.append(
            Paragraph(
                f"Generated by: {header['generated_by']}<br/>"
                f"Generated at: {header['generated_at']}",
                styles["Normal"],
            )
        )
        elements.append(Spacer(1, 24))

        for section, records in cleaned_backup.items():
            elements.append(
                Paragraph(
                    f"<b>{section.upper()}</b> ({len(records)} records)",
                    styles["Heading2"],
                )
            )
            elements.append(Spacer(1, 10))

            if not records:
                elements.append(Paragraph("No records found.", styles["Normal"]))
                elements.append(Spacer(1, 20))
                continue

            headers = list({k for r in records for k in r.keys()})
            table_data = [headers]

            for r in records:
                row = []
                for h in headers:
                    val = r.get(h, "")
                    if isinstance(val, datetime):
                        val = val.strftime("%Y-%m-%d %H:%M")
                    elif isinstance(val, (dict, list)):
                        val = json.dumps(val)
                    row.append(str(val))
                table_data.append(row)

            table = Table(table_data, repeatRows=1)
            table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2c2c2c")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                        # 🔥 FIX 3
                        ("FONTSIZE", (0, 0), (-1, -1), 7),
                        ("WORDWRAP", (0, 0), (-1, -1), True),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
                    ]
                )
            )

            elements.append(table)
            elements.append(Spacer(1, 30))

        def on_page(canvas, doc):
            canvas.setFont("Helvetica", 9)
            canvas.drawString(30, A4[1] - 40, f"{header['system']} – Backup Report")
            canvas.drawRightString(A4[0] - 30, 20, f"Page {doc.page}")

        doc.build(elements, onFirstPage=on_page, onLaterPages=on_page)
        buffer.seek(0)

        return send_file(
            buffer,
            as_attachment=True,
            download_name="backup_report.pdf",
            mimetype="application/pdf",
        )

    # -------------------------
    # DOCX BACKUP
    # -------------------------
    elif fmt == "docx":
        doc = Document()
        header = report_header()

        doc.add_heading(f"{header['system']} – System Backup", 0)
        doc.add_paragraph(f"Generated by: {header['generated_by']}")
        doc.add_paragraph(f"Generated at: {header['generated_at']}")

        for section, records in cleaned_backup.items():
            doc.add_heading(section.upper(), level=1)
            doc.add_paragraph(f"Total records: {len(records)}")

            if not records:
                continue

            table = doc.add_table(rows=1, cols=len(records[0]))
            table.style = "Light Grid"

            for i, key in enumerate(records[0].keys()):
                table.rows[0].cells[i].text = key

            for r in records[:20]:
                row = table.add_row().cells
                for i, val in enumerate(r.values()):
                    row[i].text = str(val)

        buffer = io.BytesIO()
        doc.save(buffer)
        buffer.seek(0)

        return send_file(
            buffer,
            as_attachment=True,
            download_name="backup_report.docx",
            mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )

    # -------------------------
    # XLSX BACKUP
    # -------------------------
    elif fmt == "xlsx":
        wb = Workbook()
        wb.remove(wb.active)

        for section, records in cleaned_backup.items():
            if not records:
                continue

            ws = wb.create_sheet(section[:31])

            headers = list({k for r in records for k in r.keys()})
            ws.append(headers)

            for r in records:
                row = []
                for h in headers:
                    val = r.get(h, "")
                    if isinstance(val, datetime):
                        val = val.strftime("%Y-%m-%d %H:%M")
                    elif isinstance(val, (dict, list)):
                        val = json.dumps(val)
                    row.append(val)
                ws.append(row)

        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        return send_file(
            buffer,
            as_attachment=True,
            download_name="backup_report.xlsx",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )


@manager_bp.route("/backup/config", methods=["GET"])
@jwt_required()
@role_required("Manager")
def backup_config():
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        return jsonify(
            {
                "backend": "postgres",
                "formats": ["dump"],
                "restore_enabled": bool(
                    current_app.config.get("DATABASE_RESTORE_URL")
                ),
            }
        ), 200
    return jsonify(
        {
            "backend": "mongodb",
            "formats": ["json", "pdf", "xlsx", "docx"],
            "restore_enabled": True,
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
    postgres_mode = current_app.config.get("DATABASE_BACKEND") == "postgres"
    if postgres_mode:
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

    if postgres_mode:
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

    if not file.filename.endswith(".json"):
        return jsonify({"error": "Only JSON allowed"}), 400

    if file.content_length and file.content_length > 10 * 1024 * 1024:
        return jsonify({"error": "File too large"}), 400

    try:
        backup = json_util.loads(file.read())
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid JSON file"}), 400

    if not isinstance(backup, dict) or not backup:
        return jsonify({"error": "Invalid backup structure"}), 400
    allowed_collections = set(mongo.db.list_collection_names()) | {
        "users", "departments", "years_sems", "courses", "teacher_assignments",
        "attendance", "marks", "resources", "announcements", "messages",
        "update_requests", "books", "book_issues", "book_fines", "backup_settings",
        "logs",
    }
    if any(
        collection not in allowed_collections
        or collection.startswith("system.")
        or not isinstance(records, list)
        for collection, records in backup.items()
    ):
        return jsonify({"error": "Backup contains unsupported collection data"}), 400
    required_collections = {"users", "departments", "years_sems", "logs"}
    if not required_collections.issubset(backup):
        return jsonify({"error": "Backup is missing required system collections"}), 400

    # 🔥 Auto safety backup
    safety_backup = generate_backup()
    mongo.db.safety_backups.insert_one({
        "data": safety_backup,
        "created_at": datetime.utcnow(),
        "created_by": get_jwt_identity()
    })

    # 🔥 Perform restore
    mongo.db.sessions.delete_many({})
    mongo.db.refresh_tokens.delete_many({})
    for collection, records in backup.items():
        mongo.db[collection].delete_many({})
        if records:
            mongo.db[collection].insert_many(records)

    mongo.db.logs.insert_one({
        "action": "System restored from backup",
        "performed_by": get_jwt_identity(),
        "timestamp": datetime.utcnow(),
        "level": "critical"
    })
    
    return jsonify({
        "status": "ok",
        "message": "System restored successfully"
    }), 200
    
    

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

    mongo.db.backup_settings.update_one(
        {"_id": "system"},
        {
            "$set": {
                "enabled": True,
                "frequency": frequency,
                "time": time,
                "updated_at": datetime.utcnow(),
            }
        },
        upsert=True,
    )
    try:
        schedule_backup(app, frequency, time, app.config["BACKUP_JOB"])
    except (KeyError, ValueError) as error:
        return jsonify({"error": str(error)}), 500

    mongo.db.logs.insert_one(
        {
            "action": f"Backup schedule set ({frequency} at {time})",
            "by": "Manager",
            "timestamp": datetime.utcnow(),
        }
    )

    return jsonify({"status": "ok"}), 200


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

    settings = mongo.db.backup_settings.find_one({"_id": "system"}, {"_id": 0})
    if settings is None:
        enabled = current_app.config.get("AUTO_BACKUP_ENABLED", False)
        settings = {
            "enabled": enabled,
            "frequency": "daily",
            "time": "00:00",
        }
    return jsonify({"settings": settings}), 200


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
    user_id = get_jwt_identity()
    user = mongo.db.users.find_one({"user_id": user_id}, {"_id": 0, "password": 0})
    if not user:
        return jsonify({"error": "User not found"}), 404
    return jsonify({"user": user}), 200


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

    result = {}

    for r in roles:
        result[r.lower()] = mongo.db.users.count_documents({"role": r})

    return jsonify({"status": "ok", "roles": result}), 200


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

    departments = mongo.db.departments.find(
        {}, {"_id": 0, "name": 1, "department_key": 1}
    )
    output = {}

    for d in departments:
        count = mongo.db.users.count_documents(
            {"role": "Student", "department_key": d["department_key"]}
        )
        output[d["name"]] = count

    return jsonify({"status": "ok", "distribution": output}), 200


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

    # Check department exists
    department = mongo.db.departments.find_one({"department_key": department_key})
    if not department:
        return jsonify({"msg": "Department not found"}), 404

    # Delete department
    mongo.db.departments.delete_one({"department_key": department_key})

    # Also delete related years/sems
    mongo.db.years_sems.delete_many({"department_key": department_key})

    mongo.db.logs.insert_one(
        {
            "action": "Department Deleted",
            "department_key": department_key,
            "by": "Manager",
            "timestamp": datetime.utcnow(),
        }
    )

    return jsonify({"status": "ok", "msg": "Department deleted successfully"}), 200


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

    dept = mongo.db.departments.find_one(
        {"department_key": department_key}, {"_id": 0, "name": 1, "department_key": 1}
    )

    if not dept:
        return jsonify({"error": "Department not found"}), 404

    years_cursor = mongo.db.years_sems.find({"department_key": department_key})

    years = []
    for y in years_cursor:
        y["_id"] = str(y["_id"])  # ✅ convert ObjectId
        years.append(y)

    return (
        jsonify(
            {
                "department_key": department_key,
                "department_name": dept.get("name"),
                "years": years,
            }
        ),
        200,
    )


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

    try:
        object_id = ObjectId(doc_id)
    except InvalidId:
        return jsonify({"error": "Invalid Year/Sem ID format"}), 400

    existing = mongo.db.years_sems.find_one({"_id": object_id})
    if not existing:
        return jsonify({"error": "Year/Sem not found", "debug": {"id": doc_id}}), 404

    update_fields = {}
    if "name" in data:
        update_fields["name"] = data["name"]

    if doc_type == "year":
        if "start_month" in data:
            update_fields["start_month"] = data["start_month"]
        if "end_month" in data:
            update_fields["end_month"] = data["end_month"]

    if not update_fields:
        return jsonify({"error": "No valid fields to update"}), 400

    mongo.db.years_sems.update_one({"_id": object_id}, {"$set": update_fields})

    return (
        jsonify({"message": "Updated successfully", "updated_fields": update_fields}),
        200,
    )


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

    try:
        result = mongo.db.years_sems.delete_one({"_id": ObjectId(doc_id)})

        if result.deleted_count == 0:
            return jsonify({"error": "Document not found"}), 404

        return jsonify({"message": "Deleted successfully"}), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500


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

    department = mongo.db.departments.find_one({"department_key": department_key})

    if not department:
        return jsonify({"msg": "Department not found"}), 404

    mongo.db.departments.update_one(
        {"department_key": department_key},
        {"$set": {"name": name.strip(), "description": description.strip()}},
    )

    mongo.db.logs.insert_one(
        {
            "action": "Department Updated",
            "department_key": department_key,
            "by": "Manager",
            "timestamp": datetime.utcnow(),
        }
    )

    return jsonify({"status": "ok", "msg": "Department updated successfully"}), 200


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

    # 1️⃣ Fetch all Admin users
    admins = list(
        mongo.db.users.find(
            {"role": "Admin"},
            {
                "_id": 0,  # ❌ internal id not needed
                "user_id": 1,  # ✅ PRIMARY ID
                "full_name": 1,
                "email": 1,
                "role": 1,
                "is_active": 1,
            },
        )
    )

    # 2️⃣ Fetch department assignments
    departments = list(
        mongo.db.departments.find(
            {"assigned_admin": {"$exists": True}},
            {"_id": 0, "department_key": 1, "name": 1, "assigned_admin": 1},
        )
    )

    # 3️⃣ Build admin → department map
    dept_map = {
        d["assigned_admin"]: {
            "department_key": d["department_key"],
            "department_name": d["name"],
        }
        for d in departments
    }

    # 4️⃣ Final response
    result = []
    for a in admins:
        admin_id = a.get("user_id")
        dept = dept_map.get(admin_id)

        result.append(
            {
                "id": admin_id,  # ✅ user_id = admin id
                "name": a.get("full_name"),
                "email": a.get("email"),
                "role": a.get("role"),
                "is_active": a.get("is_active", True),
                "department_key": dept["department_key"] if dept else None,
                "department_name": dept["department_name"] if dept else None,
            }
        )

    return jsonify({"status": "ok", "admins": result}), 200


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
    password = data.get("password") or ""

    # -----------------------------
    # Validations
    # -----------------------------
    if not full_name:
        return jsonify({"error": "Full name is required"}), 422

    if not email:
        return jsonify({"error": "Email is required"}), 422

    if not password or len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters"}), 422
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
        hashed = bcrypt.generate_password_hash(password)
        if isinstance(hashed, bytes):
            hashed = hashed.decode("utf-8")
        admin = User(
            organization_id=organization_id,
            public_id=user_id,
            full_name=full_name,
            email=email,
            password_hash=hashed,
            role="Admin",
            is_active=True,
        )
        try:
            db.session.add(admin)
            db.session.flush()
            _audit_manager_action("user.admin_created", "user", admin.id)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"error": "Email already exists"}), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL admin creation failed")
            return jsonify({"error": "Admin creation failed"}), 500
        return jsonify(
            {
                "status": "ok",
                "message": "Admin created successfully",
                "admin": {
                    "id": user_id,
                    "full_name": full_name,
                    "email": email,
                    "role": "Admin",
                    "is_active": True,
                },
            }
        ), 201

    # Email uniqueness
    if mongo.db.users.find_one({"email": email}):
        return jsonify({"error": "Email already exists"}), 409

    # -----------------------------
    # Generate Admin ID (user_id)
    # -----------------------------
    while True:
        user_id = "ADM" + "".join(random.choices(string.digits, k=6))
        if not mongo.db.users.find_one({"user_id": user_id}):
            break

    # -----------------------------
    # Hash password
    # -----------------------------
    hashed = bcrypt.generate_password_hash(password)
    if isinstance(hashed, bytes):
        hashed = hashed.decode("utf-8")

    # -----------------------------
    # Create admin document
    # -----------------------------
    admin_doc = {
        "user_id": user_id,  # ✅ ADMIN ID
        "full_name": full_name,
        "email": email,
        "password": hashed,
        "role": "Admin",  # 🔒 forced
        "is_active": True,
    }

    mongo.db.users.insert_one(admin_doc)

    # -----------------------------
    # Logs
    # -----------------------------
    mongo.db.logs.insert_one(
        {"action": "Admin Created", "admin_id": user_id, "by": "Manager"}
    )

    return (
        jsonify(
            {
                "status": "ok",
                "message": "Admin created successfully",
                "admin": {
                    "id": user_id,
                    "full_name": full_name,
                    "email": email,
                    "role": "Admin",
                    "is_active": True,
                },
            }
        ),
        201,
    )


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

    # Check admin exists
    admin = mongo.db.users.find_one({"user_id": admin_id, "role": "Admin"})
    if not admin:
        return jsonify({"error": "Invalid admin_id"}), 404

    # Remove assignment from all departments
    result = mongo.db.departments.update_many(
        {"assigned_admin": admin_id}, {"$unset": {"assigned_admin": ""}}
    )

    if result.matched_count == 0:
        return (
            jsonify(
                {"status": "ok", "message": "Admin was not assigned to any department"}
            ),
            200,
        )

    # Logs
    mongo.db.logs.insert_one(
        {"action": "Admin Assignment Removed", "admin_id": admin_id, "by": "Manager"}
    )

    return (
        jsonify({"status": "ok", "message": "Admin assignment removed successfully"}),
        200,
    )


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

    admin = mongo.db.users.find_one({"user_id": admin_id, "role": "Admin"})
    if not admin:
        return jsonify({"error": "Admin not found"}), 404

    update_fields = {}

    if full_name:
        update_fields["full_name"] = full_name.strip()

    if email:
        email = email.strip().lower()
        existing = mongo.db.users.find_one(
            {"email": email, "user_id": {"$ne": admin_id}}
        )
        if existing:
            return jsonify({"error": "Email already in use"}), 409
        update_fields["email"] = email

    if not update_fields:
        return jsonify({"error": "No valid fields to update"}), 400

    mongo.db.users.update_one({"user_id": admin_id}, {"$set": update_fields})

    mongo.db.logs.insert_one(
        {
            "action": "Admin Updated",
            "admin_id": admin_id,
            "updated_fields": list(update_fields.keys()),
            "by": "Manager",
        }
    )

    return jsonify({"status": "ok", "message": "Admin updated successfully"}), 200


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

    admin = mongo.db.users.find_one({"user_id": admin_id, "role": "Admin"})
    if not admin:
        return jsonify({"error": "Admin not found"}), 404

    mongo.db.users.update_one(
        {"user_id": admin_id}, {"$set": {"is_active": bool(active)}}
    )

    mongo.db.logs.insert_one(
        {
            "action": "Admin Status Changed",
            "admin_id": admin_id,
            "new_status": bool(active),
            "by": "Manager",
        }
    )

    return (
        jsonify(
            {
                "status": "ok",
                "message": f"Admin {'enabled' if active else 'disabled'} successfully",
            }
        ),
        200,
    )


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

    hashed = bcrypt.generate_password_hash(password).decode("utf-8")

    mongo.db.users.update_one(
        {"user_id": admin_id, "role": "Admin"}, {"$set": {"password": hashed}}
    )

    return jsonify({"status": "ok"}), 200


def report_header():
    return {
        "system": "EduNexus",
        "generated_at": datetime.utcnow().strftime("%d %b %Y, %H:%M UTC"),
        "generated_by": "Manager",
    }
