from flask import Blueprint, jsonify
from sqlalchemy import select

from extensions import db
from models.relational import Organization
from services.licensing import verify_license_file


setup_bp = Blueprint("setup", __name__)


def _postgres_initialized():
    return db.session.scalars(select(Organization).limit(1)).first() is not None


@setup_bp.get("/status")
def setup_status():
    initialized = _postgres_initialized()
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
    return jsonify(
        {
            "error": "Direct setup is disabled. The first Manager must accept a signed institutional invitation."
        }
    ), 403
