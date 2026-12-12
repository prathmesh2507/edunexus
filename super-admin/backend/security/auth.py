import base64
import hashlib
import hmac
import json
import secrets
import struct
import time
from datetime import datetime, timezone
from functools import wraps
from uuid import UUID

from cryptography.fernet import Fernet
from flask import current_app, g, jsonify, request
from flask_jwt_extended import create_access_token, decode_token, get_jwt
from sqlalchemy import select

from extensions import bcrypt, db
from models import PlatformAuditLog, PlatformRole, PlatformSession, PlatformUser

ROLES = {
    "SUPER_MANAGER": {"*"},
    "OPERATIONS_MANAGER": {"institutions:read", "institutions:write", "deployments:read", "deployments:write", "dashboard:read"},
    "LICENSE_MANAGER": {"institutions:read", "licenses:read", "licenses:write", "plans:read", "dashboard:read"},
    "SUPPORT_MANAGER": {"institutions:read", "support:read", "support:write", "dashboard:read"},
    "RELEASE_MANAGER": {"releases:read", "releases:write", "updates:read", "updates:write", "dashboard:read"},
}


def totp(secret, at_time=None):
    key = base64.b32decode(secret.upper() + "=" * ((8 - len(secret) % 8) % 8))
    counter = int((at_time if at_time is not None else time.time()) // 30)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 15
    code = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7fffffff) % 1000000
    return f"{code:06d}"


def encrypt_mfa_secret(secret):
    key = current_app.config.get("PLATFORM_MFA_ENCRYPTION_KEY")
    if not key:
        raise RuntimeError("PLATFORM_MFA_ENCRYPTION_KEY is required")
    return Fernet(key.encode("ascii")).encrypt(secret.encode("ascii")).decode("ascii")


def decrypt_mfa_secret(encrypted):
    key = current_app.config.get("PLATFORM_MFA_ENCRYPTION_KEY")
    if not key:
        raise RuntimeError("PLATFORM_MFA_ENCRYPTION_KEY is required")
    return Fernet(key.encode("ascii")).decrypt(encrypted.encode("ascii")).decode("ascii")


def audit(action, resource_type, resource_id=None, result="success", metadata=None):
    user = getattr(g, "platform_user", None)
    details = dict(metadata or {})
    forbidden = {"password", "token", "secret", "private_key", "database", "db_uri", "credential", "connection_string"}
    details = {key: value for key, value in details.items() if not any(term in key.lower() for term in forbidden)}
    db.session.add(PlatformAuditLog(
        actor_id=user.id if user else None,
        actor_role=user.role if user else None,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id else None,
        result=result,
        ip_address=request.remote_addr,
        sanitized_metadata=details,
    ))
    db.session.commit()


def current_platform_user():
    try:
        claims = get_jwt()
        if claims.get("purpose") != "platform":
            return None
        session = db.session.scalar(select(PlatformSession).where(
            PlatformSession.jti == claims.get("jti"),
            PlatformSession.revoked_at.is_(None),
            PlatformSession.expires_at > datetime.now(timezone.utc),
        ))
        if not session:
            return None
        return db.session.get(PlatformUser, session.user_id)
    except Exception:
        return None


def require_auth(permission=None):
    def decorate(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            auth = request.headers.get("Authorization", "")
            if not auth.startswith("Bearer "):
                return jsonify({"error": "Authentication required"}), 401
            try:
                token = auth[7:]
                claims = decode_token(token)
                g.platform_user = current_platform_user_from_claims(claims)
            except Exception:
                g.platform_user = None
            if not g.platform_user or not g.platform_user.is_active:
                return jsonify({"error": "Authentication required"}), 401
            permissions = effective_permissions(g.platform_user.role)
            if permission and permission not in permissions and "*" not in permissions:
                return jsonify({"error": "Permission denied"}), 403
            return function(*args, **kwargs)
        return wrapped
    return decorate


def current_platform_user_from_claims(claims):
    if claims.get("purpose") != "platform":
        return None
    session = db.session.scalar(select(PlatformSession).where(
        PlatformSession.jti == claims.get("jti"),
        PlatformSession.revoked_at.is_(None),
        PlatformSession.expires_at > datetime.now(timezone.utc),
    ))
    if not session:
        return None
    return db.session.get(PlatformUser, session.user_id)


def effective_permissions(role_code):
    stored = db.session.scalar(select(PlatformRole).where(PlatformRole.code == role_code))
    return set(stored.permissions or []) if stored else ROLES.get(role_code, set())


def issue_token(user):
    from flask_jwt_extended import create_access_token
    token = create_access_token(
        identity=str(user.id),
        additional_claims={"purpose": "platform", "role": user.role},
    )
    claims = decode_token(token)
    db.session.add(PlatformSession(
        user_id=user.id,
        jti=claims["jti"],
        expires_at=datetime.fromtimestamp(claims["exp"], timezone.utc),
        ip_address=request.remote_addr,
        user_agent=request.user_agent.string[:400],
    ))
    db.session.commit()
    return token


def verify_totp(secret, candidate):
    if not candidate or len(candidate) != 6 or not candidate.isdigit():
        return False
    return any(hmac.compare_digest(totp(secret, time.time() + offset), candidate) for offset in (-30, 0, 30))


def verify_recovery_code(user, submitted):
    digest = hashlib.sha256(submitted.encode("utf-8")).hexdigest()
    hashes = list(user.recovery_code_hashes or [])
    for existing in hashes:
        if hmac.compare_digest(existing, digest):
            hashes.remove(existing)
            user.recovery_code_hashes = hashes
            db.session.commit()
            return True
    return False


def new_recovery_codes():
    values = [secrets.token_urlsafe(10) for _ in range(10)]
    return values, [hashlib.sha256(value.encode("utf-8")).hexdigest() for value in values]
