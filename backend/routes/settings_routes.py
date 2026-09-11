# routes/settings_routes.py

from flask import Blueprint, jsonify, g
from datetime import datetime
from extensions import db, mongo
from models.relational import AuditEvent, SystemSetting
from flask import request
from flask_jwt_extended import jwt_required, get_jwt_identity ,get_jwt
from middleware.auth_middleware import role_required
from datetime import datetime
from middleware.auth_middleware import role_required
import os
from flask import current_app
from werkzeug.utils import secure_filename

settings_bp = Blueprint("settings_bp", __name__)

# -----------------------------
# DEFAULT SYSTEM SETTINGS
# -----------------------------
DEFAULT_SETTINGS = {
    "_id": "system",
    "system_name": "EduNexus",
    "system_logo": "/assets/images/logo.png",
    "background_image": "/assets/images/campus.jpg",
    "updated_at": datetime.utcnow()
}


def _postgres_enabled():
    return current_app.config.get("DATABASE_BACKEND") == "postgres"


def _postgres_setting(key, value):
    setting = SystemSetting.query.filter_by(
        organization_id=None,
        key=key,
    ).first()
    if setting is None:
        setting = SystemSetting(
            organization_id=None,
            key=key,
            value=value,
        )
        db.session.add(setting)
    else:
        setting.value = value
    return setting


def _postgres_audit(action, key):
    db.session.add(
        AuditEvent(
            organization_id=getattr(g, "organization_id", None),
            actor_id=getattr(g, "user_id", None),
            action=action,
            outcome="success",
            resource_type="system_setting",
            resource_id=key,
            event_details={},
        )
    )


# -----------------------------
# GET SYSTEM SETTINGS (PUBLIC)
# -----------------------------
@settings_bp.route("", methods=["GET"])
def get_system_settings():
    """
    Returns system-wide branding settings.
    Auto-creates the document if missing.
    """

    if _postgres_enabled():
        try:
            values = {}
            setting_rows = []
            for key, default in (
                ("system_name", DEFAULT_SETTINGS["system_name"]),
                ("system_logo", DEFAULT_SETTINGS["system_logo"]),
                ("background_image", DEFAULT_SETTINGS["background_image"]),
            ):
                setting = SystemSetting.query.filter_by(
                    organization_id=None,
                    key=key,
                ).first()
                if setting is None:
                    setting = _postgres_setting(key, default)
                values[key] = setting.value
                setting_rows.append(setting)
            db.session.commit()
            updated_at = max(
                (setting.updated_at for setting in setting_rows if setting.updated_at),
                default=None,
            )
            return jsonify(
                {
                    "status": "ok",
                    "settings": {
                        **values,
                        "updated_at": updated_at,
                    },
                }
            ), 200
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Unable to load PostgreSQL system settings")
            return jsonify({"error": "Unable to load system settings"}), 503

    settings = mongo.db.system_settings.find_one({"_id": "system"})

    # 🔥 Auto-create if not exists
    if not settings:
        mongo.db.system_settings.insert_one(DEFAULT_SETTINGS.copy())
        settings = DEFAULT_SETTINGS

    # Remove Mongo internal id object issues (safe)
    settings["_id"] = str(settings["_id"])

    return jsonify({
        "status": "ok",
        "settings": {
            "system_name": settings.get("system_name"),
            "system_logo": settings.get("system_logo"),
            "background_image": settings.get("background_image"),
            "updated_at": settings.get("updated_at")
        }
    }), 200

# -----------------------------
# UPDATE SYSTEM NAME (MANAGER)
# -----------------------------
@settings_bp.route("/system-name", methods=["PUT"])
@role_required("Manager")   # ✅ ONLY THIS (NO jwt_required)
def update_system_name():
    data = request.get_json() or {}
    new_name = (data.get("system_name") or "").strip()

    if not new_name or len(new_name) < 2:
        return jsonify({"error": "Valid system_name is required"}), 400

    if _postgres_enabled():
        try:
            _postgres_setting("system_name", new_name)
            _postgres_audit("Updated system name", "system_name")
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Unable to update PostgreSQL system name")
            return jsonify({"error": "Unable to update system name"}), 500
        return jsonify(
            {
                "status": "ok",
                "message": "System name updated successfully",
                "system_name": new_name,
            }
        ), 200

    mongo.db.system_settings.update_one(
        {"_id": "system"},
        {"$set": {
            "system_name": new_name,
            "updated_at": datetime.utcnow()
        }},
        upsert=True
    )

    # Log
    claims = mongo.db.sessions.find_one(
        {"jti": request.environ.get("jwt.claims", {}).get("jti")}
    )

    mongo.db.logs.insert_one({
        "action": f"Updated system name to '{new_name}'",
        "by": "Manager",
        "timestamp": datetime.utcnow()
    })

    return jsonify({
        "status": "ok",
        "message": "System name updated successfully",
        "system_name": new_name
    }), 200


@settings_bp.route("/_debug-token", methods=["GET"])
@jwt_required()
def debug_token():
    return jsonify({
        "identity": get_jwt_identity(),
        "claims": get_jwt()
    }), 200


ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg"}

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


@settings_bp.route("/logo", methods=["PUT"])
@jwt_required()
@role_required("Manager")
def upload_system_logo():
    if "logo" not in request.files:
        return jsonify({"error": "Logo file is required"}), 400

    file = request.files["logo"]

    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400

    if not allowed_file(file.filename):
        return jsonify({"error": "Invalid file type. Only png, jpg, jpeg allowed"}), 400

    # Ensure directory exists
    base_dir = os.path.abspath(
        os.path.join(current_app.root_path, "..", "frontend", "assets", "images")
    )
    os.makedirs(base_dir, exist_ok=True)

    # Always overwrite as logo.png
    filename = "logo.png"
    file_path = os.path.join(base_dir, filename)
    file.save(file_path)

    logo_url = "/assets/images/logo.png"

    # Update DB
    if _postgres_enabled():
        try:
            _postgres_setting("system_logo", logo_url)
            _postgres_audit("Updated system logo", "system_logo")
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Unable to update PostgreSQL system logo")
            return jsonify({"error": "Unable to update system logo"}), 500
        return jsonify(
            {
                "status": "ok",
                "message": "System logo updated successfully",
                "system_logo": logo_url,
            }
        ), 200

    mongo.db.system_settings.update_one(
        {"_id": "system"},
        {"$set": {
            "system_logo": logo_url,
            "updated_at": datetime.utcnow()
        }},
        upsert=True
    )

    # Log action
    mongo.db.logs.insert_one({
        "action": "Updated system logo",
        "by": "Manager",
        "timestamp": datetime.utcnow()
    })

    return jsonify({
        "status": "ok",
        "message": "System logo updated successfully",
        "system_logo": logo_url
    }), 200


@settings_bp.route("/background", methods=["PUT"])
@jwt_required()
@role_required("Manager")
def upload_system_background():
    if "background" not in request.files:
        return jsonify({"error": "Background image file is required"}), 400

    file = request.files["background"]

    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400

    if not allowed_file(file.filename):
        return jsonify({"error": "Invalid file type. Only png, jpg, jpeg allowed"}), 400

    # 🔥 FINAL SAVE PATH
    base_dir = os.path.abspath(
        os.path.join(current_app.root_path, "..", "frontend", "assets", "images")
    )
    os.makedirs(base_dir, exist_ok=True)

    file_path = os.path.join(base_dir, "campus.jpg")  # ALWAYS overwrite
    file.save(file_path)

    background_url = "/assets/images/campus.jpg"

    # Update DB
    if _postgres_enabled():
        try:
            _postgres_setting("background_image", background_url)
            _postgres_audit("Updated system background image", "background_image")
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception(
                "Unable to update PostgreSQL background image setting"
            )
            return jsonify({"error": "Unable to update background image"}), 500
        return jsonify(
            {
                "status": "ok",
                "message": "System background updated successfully",
                "background_image": background_url,
            }
        ), 200

    mongo.db.system_settings.update_one(
        {"_id": "system"},
        {"$set": {
            "background_image": background_url,
            "updated_at": datetime.utcnow()
        }},
        upsert=True
    )

    # Log action
    mongo.db.logs.insert_one({
        "action": "Updated system background image",
        "by": "Manager",
        "timestamp": datetime.utcnow()
    })

    return jsonify({
        "status": "ok",
        "message": "System background updated successfully",
        "background_image": background_url
    }), 200
