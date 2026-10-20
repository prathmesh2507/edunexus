from datetime import datetime
from uuid import uuid4

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import select

from extensions import bcrypt, db, mongo
from models.relational import Organization, User
from services.licensing import verify_license_file


setup_bp = Blueprint("setup", __name__)


def _postgres_initialized():
    return db.session.scalars(select(Organization).limit(1)).first() is not None


def _mongo_initialized():
    return mongo.db.users.find_one({"role": "Manager", "is_active": True}) is not None


@setup_bp.get("/status")
def setup_status():
    initialized = _postgres_initialized() if current_app.config["DATABASE_BACKEND"] == "postgres" else _mongo_initialized()
    result = {"initialized": initialized}
    license_file = current_app.config.get("LICENSE_FILE")
    public_key = current_app.config.get("LICENSE_PUBLIC_KEY")
    if license_file and public_key:
        result["license"] = verify_license_file(
            license_file, public_key, current_app.config.get("INSTITUTION_ID")
        )
    else:
        result["license"] = {"status": "not-configured", "valid": False}
    return jsonify(result)


@setup_bp.post("/initialize")
def initialize():
    data = request.get_json(silent=True) or {}
    name = (data.get("institution_name") or current_app.config.get("INSTITUTION_NAME") or "").strip()
    institution_type = (data.get("institution_type") or "college").strip()
    slug = (data.get("institution_slug") or "").strip().lower()
    email = (data.get("admin_email") or "").strip().lower()
    password = data.get("admin_password") or ""
    full_name = (data.get("admin_name") or "Institution Administrator").strip()

    if current_app.config["DATABASE_BACKEND"] == "postgres":
        if _postgres_initialized():
            return jsonify({"error": "Installation is already initialized"}), 409
    elif _mongo_initialized():
        return jsonify({"error": "Installation is already initialized"}), 409

    if not name or not slug or not email or len(password) < 12:
        return jsonify({"error": "Institution name, slug, administrator email, and a 12-character password are required"}), 400

    license_file = current_app.config.get("LICENSE_FILE")
    public_key = current_app.config.get("LICENSE_PUBLIC_KEY")
    institution_id = current_app.config.get("INSTITUTION_ID")
    if license_file and public_key:
        license_status = verify_license_file(license_file, public_key, institution_id)
        if not license_status["valid"]:
            return jsonify({"error": "License validation failed", "license_status": license_status["status"]}), 422

    password_hash = bcrypt.generate_password_hash(password)
    if isinstance(password_hash, bytes):
        password_hash = password_hash.decode("utf-8")

    if current_app.config["DATABASE_BACKEND"] == "postgres":
        try:
            organization = Organization(
                name=name,
                slug=slug,
                institution_type=institution_type,
                status="active",
                contact_email=email,
            )
            db.session.add(organization)
            db.session.flush()
            manager = User(
                organization_id=organization.id,
                public_id=f"MGR-{uuid4().hex[:12].upper()}",
                email=email,
                password_hash=password_hash,
                full_name=full_name,
                role="Manager",
                is_active=True,
                profile={"onboarding_completed": False},
            )
            db.session.add(manager)
            db.session.commit()
            return jsonify({"status": "initialized", "institution_id": str(organization.id)}), 201
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Installation initialization failed")
            return jsonify({"error": "Installation initialization failed"}), 500

    if mongo.db.users.find_one({"email": email}):
        return jsonify({"error": "Administrator email already exists"}), 409
    mongo.db.users.insert_one({
        "user_id": f"MGR-{uuid4().hex[:12].upper()}",
        "email": email,
        "password": password_hash,
        "full_name": full_name,
        "role": "Manager",
        "is_active": True,
        "institution": {"name": name, "slug": slug, "institution_type": institution_type},
        "created_at": datetime.utcnow(),
    })
    return jsonify({"status": "initialized"}), 201
