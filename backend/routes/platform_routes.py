import base64
import hashlib
import hmac
import os
import struct
import time

from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import create_access_token, decode_token

from extensions import bcrypt, db


platform_bp = Blueprint("platform", __name__)


def _totp(secret, for_time=None):
    try:
        key = base64.b32decode(secret.replace(" ", "").upper() + "=" * ((8 - len(secret.replace(" ", "")) % 8) % 8))
    except Exception:
        return None
    counter = int((for_time if for_time is not None else time.time()) // 30)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1000000
    return f"{code:06d}"


def _record_audit(action, status, details=None):
    current_app.logger.info(
        "platform_audit action=%s status=%s details=%s",
        action,
        status,
        details or "",
    )
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        try:
            from models.relational import PlatformAuditEvent

            db.session.add(PlatformAuditEvent(
                actor=request.headers.get("X-Platform-Actor", "platform-owner"),
                action=action,
                status=status,
                ip_address=request.remote_addr,
                details=dict(details or {}),
            ))
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Platform audit persistence failed")


def _authorized_platform_request():
    authorization = request.headers.get("Authorization", "")
    if not authorization.startswith("Bearer "):
        return False
    try:
        claims = decode_token(authorization[7:])
        return claims.get("is_platform_owner") is True
    except Exception:
        return False


@platform_bp.post("/login")
def platform_login():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username") or "")
    password = str(data.get("password") or "")
    totp_code = str(data.get("totp_code") or "")

    expected_username = current_app.config.get("PLATFORM_OWNER_USERNAME")
    password_hash = current_app.config.get("PLATFORM_OWNER_PASSWORD_HASH")
    totp_secret = current_app.config.get("PLATFORM_OWNER_TOTP_SECRET")
    if not expected_username or not password_hash or not totp_secret:
        _record_audit("login", "unconfigured")
        return jsonify({"error": "Platform owner credentials are not configured"}), 503
    if not hmac.compare_digest(username, expected_username):
        _record_audit("login", "denied", {"reason": "username"})
        return jsonify({"error": "Invalid platform owner credentials"}), 401
    try:
        valid_password = bcrypt.check_password_hash(password_hash, password)
    except Exception:
        valid_password = False
    expected_codes = {_totp(totp_secret), _totp(totp_secret, time.time() - 30), _totp(totp_secret, time.time() + 30)}
    expected_codes.discard(None)
    valid_totp = bool(totp_code) and any(hmac.compare_digest(totp_code, code) for code in expected_codes)
    if not valid_password or not valid_totp:
        _record_audit("login", "denied", {"reason": "password-or-mfa"})
        return jsonify({"error": "Invalid platform owner credentials"}), 401

    token = create_access_token(
        identity="platform-owner",
        additional_claims={"is_platform_owner": True},
    )
    _record_audit("login", "success")
    return jsonify({"access_token": token, "token_type": "Bearer"})


@platform_bp.before_request
def require_platform_owner_auth():
    if request.endpoint == "platform.platform_login":
        return None
    if not _authorized_platform_request():
        _record_audit("authorization", "denied")
        return jsonify({"error": "Platform owner authentication required"}), 401
    return None


@platform_bp.get("/health")
def platform_health():
    _record_audit("health", "success")
    return jsonify({
        "status": "ready",
        "service": "edunexus-control-plane",
        "academic_data_exposure": False,
    })
