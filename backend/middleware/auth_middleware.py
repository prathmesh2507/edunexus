"""JWT and server-side session authorization for both migration backends."""

from datetime import datetime, timezone
from functools import wraps
from uuid import UUID

from flask import current_app, g, jsonify
from flask_jwt_extended import (
    get_jwt,
    get_jwt_identity,
    verify_jwt_in_request,
)
from flask_jwt_extended.exceptions import JWTExtendedException
from sqlalchemy import select

from extensions import db, mongo
from models.relational import Session, User


def _authenticate_request():
    try:
        verify_jwt_in_request()
    except JWTExtendedException:
        return jsonify({"error": "Unauthorized access"}), 401

    claims = get_jwt()
    jti = claims.get("jti")
    if not jti:
        return jsonify({"error": "Invalid token (no jti)"}), 401

    if (
        current_app.config.get("DATABASE_BACKEND") == "postgres"
        and current_app.config.get("SQLALCHEMY_DATABASE_URI")
    ):
        try:
            session = db.session.scalars(
                select(Session).where(
                    Session.jti == jti,
                    Session.revoked.is_(False),
                    Session.expires_at > datetime.now(timezone.utc),
                )
            ).first()
            if not session:
                return jsonify({"error": "Session revoked or invalid"}), 401

            user = None
            user_id = claims.get("user_id")
            if user_id:
                try:
                    user = db.session.get(User, UUID(str(user_id)))
                except ValueError:
                    user = None
            if user is None:
                user = db.session.scalars(
                    select(User).where(User.public_id == str(get_jwt_identity()))
                ).first()
            if not user or not user.is_active:
                return jsonify({"error": "Account is unavailable"}), 401
            g.user_id = user.id
            g.organization_id = user.organization_id
            g.user_role = user.role
            g.is_platform_admin = user.is_platform_admin
            return None
        except Exception:
            current_app.logger.exception("Relational session validation failed")
            return jsonify({"error": "Authentication service unavailable"}), 503

    try:
        session = mongo.db.sessions.find_one({"jti": jti})
        if not session or session.get("revoked"):
            return jsonify({"error": "Session revoked or invalid"}), 401
        g.user_id = session.get("user_id")
        g.organization_id = session.get("organization_id")
        g.user_role = claims.get("role") or session.get("role")
        g.is_platform_admin = False
        return None
    except Exception:
        current_app.logger.exception("MongoDB session validation failed")
        return jsonify({"error": "Authentication service unavailable"}), 503


def jwt_required_custom(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        auth_error = _authenticate_request()
        if auth_error:
            return auth_error
        return fn(*args, **kwargs)

    return wrapper


def role_required(*allowed_roles):
    """Require one of the specified roles after validating the active session."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            auth_error = _authenticate_request()
            if auth_error:
                return auth_error
            if g.user_role not in allowed_roles:
                return jsonify(
                    {"error": "Access denied: insufficient permissions"}
                ), 403
            return fn(*args, **kwargs)

        return wrapper

    return decorator
