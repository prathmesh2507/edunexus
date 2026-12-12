import base64
from email.message import EmailMessage
import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import ssl
import subprocess
import tarfile
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import click
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from flask import Flask, abort, current_app, g, jsonify, request, send_file, send_from_directory
from flask.cli import with_appcontext
from flask_jwt_extended import decode_token
from sqlalchemy import func, or_, select
from sqlalchemy.exc import ArgumentError, SQLAlchemyError
from sqlalchemy.engine import make_url
from werkzeug.utils import secure_filename

from config import Config
from extensions import bcrypt, db, jwt, limiter, migrate
from models import (
    DeploymentHeartbeat,
    DeploymentRegistry,
    InstitutionRegistry,
    InstitutionSubscription,
    ManagerInvitation,
    PlatformAuditLog,
    PlatformBackupRecord,
    PlatformLicense,
    PlatformNotification,
    PlatformPermission,
    PlatformRole,
    PlatformSession,
    PlatformUser,
    SoftwareRelease,
    SubscriptionPlan,
    SupportTicket,
    UpdateJob,
)
from security.auth import (
    ROLES,
    audit,
    decrypt_mfa_secret,
    encrypt_mfa_secret,
    issue_token,
    new_recovery_codes,
    require_auth,
    verify_recovery_code,
    verify_totp,
    effective_permissions,
)


def normalize_platform_host_header(host_header):
    if not isinstance(host_header, str):
        return ""
    host = host_header.strip().lower()
    if host.startswith("["):
        closing = host.find("]")
        if closing != -1:
            return host[1:closing]
    if host.count(":") == 1:
        name, port = host.rsplit(":", 1)
        if port.isdigit():
            host = name
    return host.rstrip(".")


def platform_host_is_allowed(host_header, trusted_hosts):
    host = normalize_platform_host_header(host_header)
    if not host:
        return False
    allowed = {
        normalize_platform_host_header(value)
        for value in (trusted_hosts or [])
        if normalize_platform_host_header(value)
    }
    return host in allowed


def _json_model(row, fields):
    result = {}
    for field in fields:
        value = getattr(row, field)
        if isinstance(value, UUID):
            value = str(value)
        elif isinstance(value, (datetime, date)):
            value = value.isoformat()
        result[field] = value
    return result


def _page(query, serializer, default_size=25):
    try:
        page = max(1, int(request.args.get("page", 1)))
        per_page = min(100, max(1, int(request.args.get("per_page", default_size))))
    except ValueError:
        return None, (jsonify({"error": "page and per_page must be integers"}), 400)
    total = query.count()
    rows = query.offset((page - 1) * per_page).limit(per_page).all()
    return {
        "items": [serializer(row) for row in rows],
        "pagination": {"page": page, "per_page": per_page, "total": total, "pages": (total + per_page - 1) // per_page},
    }, None


def _uuid(value):
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


def _get(model, identifier):
    key = _uuid(identifier)
    return db.session.get(model, key) if key else None


def _contains_sensitive_key(value):
    sensitive_terms = ("password", "database", "db_uri", "credential", "secret", "private_key", "token", "connection_string")
    if isinstance(value, dict):
        return any(
            any(term in str(key).lower() for term in sensitive_terms)
            or _contains_sensitive_key(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_contains_sensitive_key(item) for item in value)
    return False


def _signing_key(config_name):
    key_path = current_app.config.get(config_name)
    if not key_path or not Path(key_path).is_file():
        raise RuntimeError(f"{config_name} is not configured")
    key = serialization.load_pem_private_key(Path(key_path).read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise RuntimeError(f"{config_name} must contain an Ed25519 private key")
    return key


def _validate_signing_key_pair(private_path, public_path, label):
    private_key = serialization.load_pem_private_key(Path(private_path).read_bytes(), password=None)
    public_key = serialization.load_pem_public_key(Path(public_path).read_bytes())
    if not isinstance(private_key, Ed25519PrivateKey) or not isinstance(public_key, Ed25519PublicKey):
        raise ValueError(f"{label} key pair must use Ed25519")
    private_public = private_key.public_key().public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw,
    )
    configured_public = public_key.public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw,
    )
    if not hmac.compare_digest(private_public, configured_public):
        raise ValueError(f"{label} public key does not match its private key")


def _validate_distinct_signing_keys(public_paths):
    seen = set()
    for path in public_paths:
        public_key = serialization.load_pem_public_key(Path(path).read_bytes())
        raw_key = public_key.public_bytes(
            serialization.Encoding.Raw,
            serialization.PublicFormat.Raw,
        )
        if raw_key in seen:
            raise ValueError("License, release, and invitation signing keys must be distinct")
        seen.add(raw_key)


def _b64url(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _utc_datetime(value):
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _manager_invitation_payload(token):
    if not isinstance(token, str) or len(token) > 8192:
        raise ValueError("Malformed invitation token")
    parts = token.split(".")
    if len(parts) != 2 or any(
        not re.fullmatch(r"[A-Za-z0-9_-]+", part) for part in parts
    ):
        raise ValueError("Malformed invitation token")
    encoded_payload, encoded_signature = parts
    payload_bytes = base64.urlsafe_b64decode(
        encoded_payload + "=" * (-len(encoded_payload) % 4)
    )
    signature = base64.urlsafe_b64decode(
        encoded_signature + "=" * (-len(encoded_signature) % 4)
    )
    if (
        _b64url(payload_bytes) != encoded_payload
        or _b64url(signature) != encoded_signature
    ):
        raise ValueError("Malformed invitation token")
    if len(signature) != 64:
        raise ValueError("Malformed invitation signature")
    public_path = current_app.config.get(
        "MANAGER_INVITATION_SIGNING_PUBLIC_KEY_FILE"
    )
    if not public_path or not Path(public_path).is_file():
        raise RuntimeError("Manager invitation public key is not configured")
    public_key = serialization.load_pem_public_key(Path(public_path).read_bytes())
    if not isinstance(public_key, Ed25519PublicKey):
        raise RuntimeError("Manager invitation public key must use Ed25519")
    try:
        public_key.verify(signature, payload_bytes)
        payload = json.loads(payload_bytes)
    except Exception as exc:
        raise ValueError("Invalid invitation token") from exc
    if not isinstance(payload, dict) or payload.get("aud") != "edunexus:first-manager":
        raise ValueError("Invalid invitation payload")
    return payload


def _send_manager_invitation(email, invitation_url, institution_name):
    server = current_app.config.get("MAIL_SERVER")
    sender = current_app.config.get("MAIL_DEFAULT_SENDER")
    use_tls = bool(current_app.config.get("MAIL_USE_TLS"))
    use_ssl = bool(current_app.config.get("MAIL_USE_SSL"))
    if not server or not sender or (use_tls and use_ssl) or not (use_tls or use_ssl):
        raise RuntimeError("Secure SMTP settings are required to send invitations")
    username = current_app.config.get("MAIL_USERNAME")
    password = current_app.config.get("MAIL_PASSWORD")
    if bool(username) != bool(password):
        raise RuntimeError("SMTP username and password must be configured together")

    message = EmailMessage()
    message["Subject"] = f"EduNexus Manager invitation — {institution_name}"
    message["From"] = sender
    message["To"] = email
    message.set_content(
        f"You have been invited to become the first Manager of {institution_name}.\n\n"
        f"Accept the invitation and create your password here:\n{invitation_url}\n\n"
        "This single-use invitation expires in 24 hours. If you did not expect it, "
        "you can ignore this message."
    )
    context = ssl.create_default_context()
    if use_ssl:
        connection = smtplib.SMTP_SSL(
            server,
            int(current_app.config.get("MAIL_PORT", 465)),
            context=context,
            timeout=15,
        )
    else:
        connection = smtplib.SMTP(
            server,
            int(current_app.config.get("MAIL_PORT", 587)),
            timeout=15,
        )
    with connection:
        if use_tls:
            connection.starttls(context=context)
        if username:
            connection.login(username, password)
        connection.send_message(message)


def _issue_manager_invitation(institution, email, application_url):
    now = datetime.now(timezone.utc)
    invitation_id = secrets.token_urlsafe(24)
    expires_at = now + timedelta(hours=24)
    slug = re.sub(
        r"[^a-z0-9]+",
        "-",
        institution.institution_code.lower(),
    ).strip("-")
    payload = {
        "aud": "edunexus:first-manager",
        "invitation_id": invitation_id,
        "institution_id": str(institution.id),
        "institution_name": institution.name,
        "institution_slug": slug,
        "institution_type": institution.institution_type,
        "email": email,
        "issued_at": int(now.timestamp()),
        "expires_at": int(expires_at.timestamp()),
        "nonce": secrets.token_urlsafe(32),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    signature = _signing_key("MANAGER_INVITATION_SIGNING_PRIVATE_KEY_FILE").sign(
        canonical
    )
    token = f"{_b64url(canonical)}.{_b64url(signature)}"
    return payload, token, expires_at


def _seed_rbac():
    known_permissions = set()
    for role_code, permissions in ROLES.items():
        known_permissions.update(permissions.difference({"*"}))
        role = db.session.scalar(select(PlatformRole).where(PlatformRole.code == role_code))
        if not role:
            db.session.add(PlatformRole(
                code=role_code,
                name=role_code.replace("_", " ").title(),
                permissions=sorted(permissions),
                is_system=True,
            ))
    for code in sorted(known_permissions):
        if not db.session.scalar(select(PlatformPermission.id).where(PlatformPermission.code == code)):
            db.session.add(PlatformPermission(code=code, description=f"Platform permission: {code}"))
    db.session.commit()


def _license_document(institution, plan, expires_on, student_limit, modules, grace_days, license_id=None):
    payload = {
        "license_id": license_id or f"LIC-{date.today():%Y%m%d}-{uuid4().hex[:12].upper()}",
        "institution_id": str(institution.id),
        "institution_name": institution.name,
        "plan": plan.code,
        "issue_date": date.today().isoformat(),
        "expires_at": expires_on.isoformat(),
        "student_limit": student_limit,
        "enabled_modules": modules,
        "license_status": "active",
        "license_version": 1,
        "grace_days": grace_days,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    signature = base64.b64encode(_signing_key("LICENSE_SIGNING_PRIVATE_KEY_FILE").sign(canonical)).decode("ascii")
    return {"payload": payload, "signature": signature}


def _institution_json(row):
    return _json_model(row, [
        "id", "institution_code", "name", "institution_type", "contact_person",
        "official_email", "phone", "address", "city", "state", "country",
        "website", "status", "notes", "onboarding_step", "onboarding_data",
        "created_at", "archived_at",
    ])


def _license_json(row):
    result = _json_model(row, [
        "id", "license_id", "institution_id", "plan_id", "status", "issued_on",
        "expires_on", "student_limit", "enabled_modules", "grace_days",
        "license_version", "created_at", "revoked_at",
    ])
    result["signed_document"] = row.signed_document
    return result


def _deployment_json(row):
    return _json_model(row, [
        "id", "institution_id", "installation_id", "deployment_type",
        "application_url", "software_version", "environment", "health_status",
        "registration_status", "update_mode", "update_window", "telemetry_enabled",
        "last_heartbeat_at", "storage_usage_bytes", "database_connected", "created_at",
    ])


def _release_json(row):
    return _json_model(row, [
        "id", "version", "release_notes", "compatibility", "is_security_update",
        "requires_migration", "artifact_filename", "artifact_sha256", "status",
        "manifest", "manifest_signature", "published_at", "created_at",
    ])


def _ticket_json(row):
    return _json_model(row, [
        "id", "ticket_code", "institution_id", "subject", "description",
        "priority", "category", "status", "assigned_user_id",
        "resolution_details", "created_at", "updated_at",
    ])


def create_app(test_config=None):
    app = Flask(__name__, static_folder="../frontend", static_url_path="")
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    database_url = app.config.get("SQLALCHEMY_DATABASE_URI")
    if not app.config.get("TESTING"):
        missing = [
            key
            for key in (
                "SECRET_KEY",
                "JWT_SECRET_KEY",
                "SQLALCHEMY_DATABASE_URI",
                "PLATFORM_MFA_ENCRYPTION_KEY",
            )
            if not app.config.get(key)
        ]
        if missing:
            raise RuntimeError("Missing required Super Admin configuration: " + ", ".join(missing))
        try:
            database_driver = make_url(database_url).get_backend_name()
        except (ArgumentError, TypeError):
            raise RuntimeError(
                "SUPER_ADMIN_DATABASE_URL is not a valid SQLAlchemy URL."
            ) from None
        if database_driver != "postgresql":
            raise RuntimeError(
                "The Super Admin control plane requires its own PostgreSQL database."
            )
        missing = [
            key
            for key in ("CONTROL_PLANE_PUBLIC_URL", "TRUSTED_HOSTS")
            if not app.config.get(key)
        ]
        if missing:
            raise RuntimeError(
                "Missing required Super Admin configuration: " + ", ".join(missing)
            )
        if urlsplit(app.config["CONTROL_PLANE_PUBLIC_URL"]).scheme.lower() != "https":
            raise RuntimeError("CONTROL_PLANE_PUBLIC_URL must use HTTPS in production.")
        if "*" in app.config["TRUSTED_HOSTS"]:
            raise RuntimeError("TRUSTED_HOSTS must explicitly list allowed host names.")
        if not app.config.get("SESSION_COOKIE_SECURE"):
            raise RuntimeError("Super Admin session cookies must be Secure.")
        if not app.config.get("REDIS_URL") or app.config["REDIS_URL"].startswith("memory://"):
            raise RuntimeError("Super Admin production requires Redis-backed rate-limit storage.")
        if not app.config.get("PLATFORM_BACKUP_ENCRYPTION_KEY"):
            raise RuntimeError("PLATFORM_BACKUP_ENCRYPTION_KEY is required in production.")
        try:
            Fernet(app.config["PLATFORM_BACKUP_ENCRYPTION_KEY"].encode("ascii"))
        except (UnicodeEncodeError, ValueError):
            raise RuntimeError("PLATFORM_BACKUP_ENCRYPTION_KEY must be a valid Fernet key.") from None
        if len(app.config["SECRET_KEY"]) < 32 or len(app.config["JWT_SECRET_KEY"]) < 32:
            raise RuntimeError("Super Admin signing secrets must contain at least 32 characters.")
        key_files = (
            app.config.get("LICENSE_SIGNING_PRIVATE_KEY_FILE"),
            app.config.get("LICENSE_SIGNING_PUBLIC_KEY_FILE"),
            app.config.get("RELEASE_SIGNING_PRIVATE_KEY_FILE"),
            app.config.get("RELEASE_SIGNING_PUBLIC_KEY_FILE"),
            app.config.get("MANAGER_INVITATION_SIGNING_PRIVATE_KEY_FILE"),
            app.config.get("MANAGER_INVITATION_SIGNING_PUBLIC_KEY_FILE"),
        )
        if any(not value or not Path(value).is_file() for value in key_files):
            raise RuntimeError("All external Ed25519 signing key pairs must exist.")
        try:
            Fernet(app.config["PLATFORM_MFA_ENCRYPTION_KEY"].encode("ascii"))
            _validate_signing_key_pair(key_files[0], key_files[1], "License signing")
            _validate_signing_key_pair(key_files[2], key_files[3], "Release signing")
            _validate_signing_key_pair(key_files[4], key_files[5], "Manager invitation signing")
            _validate_distinct_signing_keys(
                (key_files[1], key_files[3], key_files[5])
            )
        except SQLAlchemyError as exc:
            raise RuntimeError("MFA encryption key and external Ed25519 key pairs must be valid and match.") from exc

    db.init_app(app)
    migrate.init_app(app, db, directory=os.path.join(os.path.dirname(__file__), "migrations"))
    bcrypt.init_app(app)
    jwt.init_app(app)
    limiter.init_app(app)
    if not app.config.get("TESTING"):
        with app.app_context():
            try:
                db.session.execute(select(1))
            except Exception as exc:
                db.session.rollback()
                raise RuntimeError(
                    "Unable to connect using the configured Super Admin PostgreSQL URL "
                    f"({type(exc).__name__})."
                ) from None

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    if not app.config.get("TESTING"):
        @app.before_request
        def validate_platform_host():
            trusted_hosts = app.config.get("TRUSTED_HOSTS") or []
            if "*" in trusted_hosts:
                abort(421)
            if not platform_host_is_allowed(request.host, trusted_hosts):
                abort(421)

    @app.get("/health/live")
    def live():
        return {"status": "ok"}

    @app.get("/health/ready")
    def ready():
        try:
            db.session.execute(select(1))
            ratelimit_uri = app.config.get("RATELIMIT_STORAGE_URI") or ""
            if ratelimit_uri.startswith(("redis://", "rediss://")):
                import redis

                redis_client = redis.Redis.from_url(
                    ratelimit_uri,
                    socket_connect_timeout=2,
                    socket_timeout=2,
                )
                redis_client.ping()
            return {"status": "ready", "database": "platform-postgresql"}
        except Exception:
            app.logger.exception("Control-plane readiness check failed")
            return {"status": "not-ready"}, 503

    def platform_invitation_record(token):
        payload = _manager_invitation_payload(token)
        invitation_id = payload.get("invitation_id")
        if not isinstance(invitation_id, str):
            raise ValueError("Invalid invitation identifier")
        row = db.session.scalar(
            select(ManagerInvitation).where(
                ManagerInvitation.invitation_id == invitation_id
            )
        )
        expected_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
        if (
            not row
            or not hmac.compare_digest(row.token_hash, expected_hash)
            or payload.get("institution_id") != str(row.institution_id)
            or payload.get("email") != row.email
        ):
            return payload, None
        return payload, row

    @app.post("/api/v1/invitations/status")
    @limiter.limit("30 per minute")
    def manager_invitation_status():
        token = (request.get_json(silent=True) or {}).get("token")
        try:
            payload, row = platform_invitation_record(token)
        except RuntimeError:
            current_app.logger.exception("Manager invitation status key is unavailable")
            return jsonify({"status": "unknown"}), 503
        except ValueError:
            return jsonify({"status": "unknown"}), 401
        if not row:
            return jsonify({"status": "unknown"}), 404
        now = datetime.now(timezone.utc)
        if _utc_datetime(row.expires_at) <= now or int(payload.get("expires_at", 0)) <= int(now.timestamp()):
            if row.status == "sent":
                row.status = "expired"
                db.session.commit()
            return jsonify({"status": "expired"}), 410
        if row.status == "revoked":
            return jsonify({"status": "revoked"}), 410
        if row.status == "accepted":
            return jsonify({"status": "accepted"}), 200
        if row.status != "sent":
            return jsonify({"status": "unknown"}), 404
        return jsonify({"status": "active"}), 200

    @app.post("/api/v1/invitations/accepted")
    @limiter.limit("10 per minute")
    def manager_invitation_accepted():
        token = (request.get_json(silent=True) or {}).get("token")
        try:
            _payload, row = platform_invitation_record(token)
        except RuntimeError:
            current_app.logger.exception("Manager invitation completion key is unavailable")
            return jsonify({"error": "Invitation verification is unavailable"}), 503
        except ValueError:
            return jsonify({"error": "Invitation is invalid"}), 401
        if not row or _utc_datetime(row.expires_at) <= datetime.now(timezone.utc):
            return jsonify({"error": "Invitation is invalid or expired"}), 404
        if row.status == "revoked":
            return jsonify({"error": "Invitation was revoked"}), 410
        if row.status == "accepted":
            return jsonify({"status": "accepted"}), 200
        if row.status != "sent":
            return jsonify({"error": "Invitation is not active"}), 409
        row.status = "accepted"
        row.accepted_at = datetime.now(timezone.utc)
        db.session.commit()
        audit(
            "institution.manager_invitation_accepted",
            "manager_invitation",
            row.invitation_id,
            metadata={"institution_id": str(row.institution_id)},
        )
        return jsonify({"status": "accepted"}), 200

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.post("/api/v1/auth/login")
    @limiter.limit("5 per minute")
    def login():
        data = request.get_json(silent=True) or {}
        email = str(data.get("email") or "").strip().lower()
        password = str(data.get("password") or "")
        code = str(data.get("totp_code") or "")
        recovery_code = str(data.get("recovery_code") or "")
        user = db.session.scalar(select(PlatformUser).where(func.lower(PlatformUser.email) == email))
        now = datetime.now(timezone.utc)
        if not user or not user.is_active:
            return jsonify({"error": "Invalid credentials or MFA code"}), 401
        if user.locked_until and user.locked_until > now:
            return jsonify({"error": "Account temporarily locked"}), 423
        try:
            valid_password = bcrypt.check_password_hash(user.password_hash, password)
        except ValueError:
            valid_password = False
        valid_mfa = False
        if valid_password:
            secret = decrypt_mfa_secret(user.mfa_secret_encrypted)
            valid_mfa = verify_totp(secret, code)
            if not valid_mfa and recovery_code:
                valid_mfa = verify_recovery_code(user, recovery_code)
        if not valid_password or not valid_mfa:
            user.failed_login_count += 1
            if user.failed_login_count >= 5:
                user.locked_until = now + timedelta(minutes=15)
                user.failed_login_count = 0
            db.session.commit()
            audit("auth.login", "platform_user", user.id, "denied", {"email": email})
            return jsonify({"error": "Invalid credentials or MFA code"}), 401
        user.failed_login_count = 0
        user.locked_until = None
        user.last_login_at = now
        db.session.commit()
        token = issue_token(user)
        audit("auth.login", "platform_user", user.id, "success")
        return jsonify({"access_token": token, "token_type": "Bearer", "user": {
            "id": str(user.id), "email": user.email, "full_name": user.full_name, "role": user.role,
        }})

    @app.post("/api/v1/auth/logout")
    @require_auth()
    def logout():
        claims = decode_token(request.headers["Authorization"][7:])
        session = db.session.scalar(select(PlatformSession).where(PlatformSession.jti == claims["jti"]))
        if session:
            session.revoked_at = datetime.now(timezone.utc)
            db.session.commit()
        audit("auth.logout", "platform_user", g_user_id())
        return jsonify({"status": "logged_out"})

    @app.get("/api/v1/auth/me")
    @require_auth()
    def me():
        user = request_platform_user()
        return jsonify({"id": str(user.id), "email": user.email, "full_name": user.full_name, "role": user.role})

    @app.post("/api/v1/auth/recovery")
    @limiter.limit("3 per hour")
    def password_recovery():
        data = request.get_json(silent=True) or {}
        user = db.session.scalar(select(PlatformUser).where(func.lower(PlatformUser.email) == str(data.get("email", "")).lower()))
        if user and data.get("recovery_code") and data.get("new_password"):
            if len(str(data["new_password"])) < 14:
                return jsonify({"error": "Password must be at least 14 characters"}), 400
            if verify_recovery_code(user, str(data["recovery_code"])):
                user.password_hash = bcrypt.generate_password_hash(str(data["new_password"])).decode("utf-8")
                db.session.query(PlatformSession).filter_by(user_id=user.id, revoked_at=None).update(
                    {"revoked_at": datetime.now(timezone.utc)}
                )
                db.session.commit()
                audit("auth.password_recovery", "platform_user", user.id)
        return jsonify({"status": "if the account and recovery code match, credentials were updated"})

    @app.get("/api/v1/auth/sessions")
    @require_auth()
    def sessions_list():
        user = request_platform_user()
        rows = db.session.scalars(select(PlatformSession).where(
            PlatformSession.user_id == user.id,
            PlatformSession.revoked_at.is_(None),
        ).order_by(PlatformSession.created_at.desc())).all()
        return jsonify([_json_model(row, ["id", "created_at", "expires_at", "ip_address", "user_agent"]) for row in rows])

    @app.delete("/api/v1/auth/sessions/<session_id>")
    @require_auth()
    def session_revoke(session_id):
        user = request_platform_user()
        row = _get(PlatformSession, session_id)
        if not row or row.user_id != user.id:
            return jsonify({"error": "Session not found"}), 404
        row.revoked_at = datetime.now(timezone.utc)
        db.session.commit()
        audit("auth.session_revoked", "platform_session", row.id)
        return jsonify({"status": "revoked"})

    @app.post("/api/v1/auth/mfa/setup")
    @require_auth()
    def mfa_setup():
        user = request_platform_user()
        secret = base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")
        user.pending_mfa_secret_encrypted = encrypt_mfa_secret(secret)
        db.session.commit()
        audit("auth.mfa_setup_started", "platform_user", user.id)
        return jsonify({"secret": secret, "otpauth_uri": f"otpauth://totp/EduNexus%20Platform:{user.email}?secret={secret}&issuer=EduNexus%20Platform"})

    @app.post("/api/v1/auth/mfa/verify")
    @require_auth()
    def mfa_verify():
        user = request_platform_user()
        data = request.get_json(silent=True) or {}
        if not user.pending_mfa_secret_encrypted:
            return jsonify({"error": "No MFA change is pending"}), 409
        pending_secret = decrypt_mfa_secret(user.pending_mfa_secret_encrypted)
        if not verify_totp(pending_secret, str(data.get("totp_code") or "")):
            return jsonify({"error": "Invalid authenticator code"}), 401
        recovery_codes, recovery_hashes = new_recovery_codes()
        user.mfa_secret_encrypted = encrypt_mfa_secret(pending_secret)
        user.pending_mfa_secret_encrypted = None
        user.recovery_code_hashes = recovery_hashes
        db.session.commit()
        audit("auth.mfa_changed", "platform_user", user.id)
        return jsonify({"status": "mfa_updated", "recovery_codes": recovery_codes})

    @app.post("/api/v1/auth/mfa/recovery")
    @limiter.limit("3 per hour")
    def mfa_recovery():
        data = request.get_json(silent=True) or {}
        email = str(data.get("email") or "").strip().lower()
        recovery_code = str(data.get("recovery_code") or "")
        user = db.session.scalar(select(PlatformUser).where(func.lower(PlatformUser.email) == email))
        if user and recovery_code and verify_recovery_code(user, recovery_code):
            codes, hashes = new_recovery_codes()
            user.recovery_code_hashes = hashes
            db.session.commit()
            audit("auth.recovery_codes_rotated", "platform_user", user.id)
            return jsonify({"recovery_codes": codes})
        return jsonify({"error": "Account or recovery code is invalid"}), 401

    @app.get("/api/v1/dashboard/overview")
    @require_auth("dashboard:read")
    def dashboard_overview():
        counts = {
            "total_institutions": db.session.scalar(select(func.count()).select_from(InstitutionRegistry)) or 0,
            "active_institutions": db.session.scalar(select(func.count()).select_from(InstitutionRegistry).where(InstitutionRegistry.status == "active")) or 0,
            "suspended_institutions": db.session.scalar(select(func.count()).select_from(InstitutionRegistry).where(InstitutionRegistry.status == "suspended")) or 0,
            "archived_institutions": db.session.scalar(select(func.count()).select_from(InstitutionRegistry).where(InstitutionRegistry.status == "archived")) or 0,
            "active_licenses": db.session.scalar(select(func.count()).select_from(PlatformLicense).where(PlatformLicense.status == "active", PlatformLicense.expires_on >= date.today())) or 0,
            "expired_licenses": db.session.scalar(select(func.count()).select_from(PlatformLicense).where(PlatformLicense.expires_on < date.today())) or 0,
            "registered_deployments": db.session.scalar(select(func.count()).select_from(DeploymentRegistry)) or 0,
            "healthy_deployments": db.session.scalar(select(func.count()).select_from(DeploymentRegistry).where(DeploymentRegistry.health_status == "healthy")) or 0,
            "unhealthy_deployments": db.session.scalar(select(func.count()).select_from(DeploymentRegistry).where(DeploymentRegistry.health_status == "unhealthy")) or 0,
            "pending_support_tickets": db.session.scalar(select(func.count()).select_from(SupportTicket).where(SupportTicket.status.in_(["open", "in_progress", "waiting_institution"]))) or 0,
            "available_releases": db.session.scalar(select(func.count()).select_from(SoftwareRelease).where(SoftwareRelease.status == "published")) or 0,
            "expiring_licenses": db.session.scalar(select(func.count()).select_from(PlatformLicense).where(PlatformLicense.status == "active", PlatformLicense.expires_on >= date.today(), PlatformLicense.expires_on <= date.today() + timedelta(days=30))) or 0,
        }
        recent_institutions = db.session.scalars(select(InstitutionRegistry).order_by(InstitutionRegistry.created_at.desc()).limit(5)).all()
        recent_audit = db.session.scalars(select(PlatformAuditLog).order_by(PlatformAuditLog.created_at.desc()).limit(8)).all()
        return jsonify({
            "metrics": counts,
            "recent_institutions": [_institution_json(row) for row in recent_institutions],
            "recent_activity": [_json_model(row, ["id", "actor_role", "action", "resource_type", "resource_id", "result", "created_at"]) for row in recent_audit],
        })

    @app.route("/api/v1/institutions", methods=["GET", "POST"])
    @require_auth("institutions:read")
    def institutions():
        if request.method == "GET":
            query = db.session.query(InstitutionRegistry).order_by(InstitutionRegistry.created_at.desc())
            search = request.args.get("q", "").strip()
            if search:
                query = query.filter(or_(InstitutionRegistry.name.ilike(f"%{search}%"), InstitutionRegistry.institution_code.ilike(f"%{search}%"), InstitutionRegistry.official_email.ilike(f"%{search}%")))
            if request.args.get("status"):
                    query = query.filter(InstitutionRegistry.status == request.args["status"])
            result, error = _page(query, _institution_json)
            if error:
                return error
            return jsonify(result)
        if not role_has("institutions:write"):
            return jsonify({"error": "Permission denied"}), 403
        data = request.get_json(silent=True) or {}
        required = ("institution_code", "name", "institution_type", "official_email")
        if any(not str(data.get(field, "")).strip() for field in required):
            return jsonify({"error": "Institution code, name, type and official email are required"}), 400
        institution = InstitutionRegistry(
            institution_code=str(data["institution_code"]).strip().upper(),
            name=str(data["name"]).strip(),
            institution_type=str(data["institution_type"]).strip(),
            official_email=str(data["official_email"]).strip().lower(),
            contact_person=data.get("contact_person"),
            phone=data.get("phone"),
            address=data.get("address"),
            city=data.get("city"),
            state=data.get("state"),
            country=data.get("country"),
            website=data.get("website"),
            notes=data.get("notes"),
            onboarding_data={},
        )
        db.session.add(institution)
        try:
            db.session.flush()
            audit("institution.created", "institution", institution.id, metadata={"institution_code": institution.institution_code})
        except Exception as exc:
            db.session.rollback()
            if "unique" in str(exc).lower():
                return jsonify({"error": "Institution code already exists"}), 409
            current_app.logger.exception("Institution registration failed")
            return jsonify({"error": "Institution could not be created"}), 500
        return jsonify(_institution_json(institution)), 201

    @app.get("/api/v1/institutions/<institution_id>")
    @require_auth("institutions:read")
    def institution_detail(institution_id):
        row = _get(InstitutionRegistry, institution_id)
        if not row:
            return jsonify({"error": "Institution not found"}), 404
        return jsonify(_institution_json(row))

    @app.post("/api/v1/institutions/<institution_id>/manager-invitations")
    @require_auth("institutions:write")
    @limiter.limit("10 per hour")
    def manager_invitation_create(institution_id):
        actor = request_platform_user()
        if actor.role != "SUPER_MANAGER":
            return jsonify({"error": "Only a Super Manager may invite the first institutional Manager"}), 403
        institution = _get(InstitutionRegistry, institution_id)
        if not institution or institution.status == "archived":
            return jsonify({"error": "Institution not found or archived"}), 404
        data = request.get_json(silent=True) or {}
        email = str(data.get("email") or "").strip().lower()
        if (
            len(email) > 320
            or "\r" in email
            or "\n" in email
            or email.count("@") != 1
            or "." not in email.rsplit("@", 1)[-1]
        ):
            return jsonify({"error": "A valid Manager email is required"}), 400
        deployment = db.session.scalar(
            select(DeploymentRegistry)
            .where(
                DeploymentRegistry.institution_id == institution.id,
                DeploymentRegistry.registration_status == "active",
            )
            .order_by(DeploymentRegistry.created_at.desc())
        )
        if not deployment or not deployment.application_url:
            return jsonify({"error": "Register the institution's application URL before issuing an invitation"}), 409
        parsed_url = urlsplit(deployment.application_url)
        if (
            parsed_url.scheme not in {"https", "http"}
            or not parsed_url.hostname
            or parsed_url.username
            or parsed_url.password
            or parsed_url.query
            or parsed_url.fragment
            or (
                parsed_url.scheme != "https"
                and parsed_url.hostname not in {"localhost", "127.0.0.1"}
            )
        ):
            return jsonify({"error": "The institution application URL must use HTTPS"}), 409
        active = db.session.scalar(
            select(ManagerInvitation.id).where(
                ManagerInvitation.institution_id == institution.id,
                ManagerInvitation.email == email,
                ManagerInvitation.status == "sent",
                ManagerInvitation.expires_at > datetime.now(timezone.utc),
            )
        )
        if active:
            return jsonify({"error": "An active invitation already exists for this email"}), 409
        try:
            payload, token, expires_at = _issue_manager_invitation(
                institution,
                email,
                deployment.application_url,
            )
        except (RuntimeError, OSError, ValueError):
            current_app.logger.exception("Manager invitation signing is unavailable")
            return jsonify({"error": "Invitation signing is unavailable"}), 503
        row = ManagerInvitation(
            invitation_id=payload["invitation_id"],
            institution_id=institution.id,
            email=email,
            token_hash=hashlib.sha256(token.encode("ascii")).hexdigest(),
            status="pending_delivery",
            expires_at=expires_at,
            created_by_id=actor.id,
        )
        db.session.add(row)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Manager invitation could not be recorded")
            return jsonify({"error": "Invitation could not be recorded"}), 500
        invitation_url = (
            deployment.application_url.rstrip("/")
            + "/accept-invitation.html#token="
            + token
        )
        try:
            _send_manager_invitation(email, invitation_url, institution.name)
        except Exception:
            row.status = "delivery_failed"
            db.session.commit()
            audit(
                "institution.manager_invitation_delivery_failed",
                "manager_invitation",
                row.invitation_id,
                result="failed",
                metadata={"institution_id": str(institution.id)},
            )
            current_app.logger.exception("Manager invitation email delivery failed")
            return jsonify({"error": "Invitation email could not be delivered"}), 502
        row.status = "sent"
        db.session.commit()
        audit(
            "institution.manager_invitation_created",
            "manager_invitation",
            row.invitation_id,
            metadata={"institution_id": str(institution.id)},
        )
        return jsonify(
            {
                "invitation_id": row.invitation_id,
                "email": row.email,
                "status": row.status,
                "expires_at": row.expires_at.isoformat(),
            }
        ), 201

    @app.get("/api/v1/institutions/<institution_id>/manager-invitations")
    @require_auth("institutions:read")
    def manager_invitation_list(institution_id):
        institution = _get(InstitutionRegistry, institution_id)
        if not institution:
            return jsonify({"error": "Institution not found"}), 404
        rows = db.session.scalars(
            select(ManagerInvitation)
            .where(ManagerInvitation.institution_id == institution.id)
            .order_by(ManagerInvitation.created_at.desc())
            .limit(100)
        ).all()
        return jsonify(
            [
                _json_model(row, ["invitation_id", "email", "status", "expires_at", "accepted_at", "revoked_at", "created_at"])
                for row in rows
            ]
        )

    @app.post("/api/v1/institutions/<institution_id>/manager-invitations/<invitation_id>/revoke")
    @require_auth("institutions:write")
    def manager_invitation_revoke(institution_id, invitation_id):
        actor = request_platform_user()
        if actor.role != "SUPER_MANAGER":
            return jsonify({"error": "Only a Super Manager may revoke a Manager invitation"}), 403
        row = db.session.scalar(
            select(ManagerInvitation).where(
                ManagerInvitation.institution_id == _uuid(institution_id),
                ManagerInvitation.invitation_id == invitation_id,
            )
        )
        if not row:
            return jsonify({"error": "Invitation not found"}), 404
        if row.status == "accepted":
            return jsonify({"error": "An accepted invitation cannot be revoked"}), 409
        if row.status == "revoked":
            return jsonify({"status": "revoked"}), 200
        row.status = "revoked"
        row.revoked_at = datetime.now(timezone.utc)
        db.session.commit()
        audit(
            "institution.manager_invitation_revoked",
            "manager_invitation",
            row.invitation_id,
            metadata={"institution_id": str(row.institution_id)},
        )
        return jsonify({"status": "revoked"}), 200

    @app.patch("/api/v1/institutions/<institution_id>")
    @require_auth("institutions:write")
    def institution_update(institution_id):
        row = _get(InstitutionRegistry, institution_id)
        if not row or row.status == "archived":
            return jsonify({"error": "Institution not found or archived"}), 404
        data = request.get_json(silent=True) or {}
        allowed = {"name", "institution_type", "contact_person", "official_email", "phone", "address", "city", "state", "country", "website", "notes"}
        for key in allowed.intersection(data):
            setattr(row, key, str(data[key]).strip() if data[key] is not None else None)
        db.session.commit()
        audit("institution.updated", "institution", row.id, metadata={"fields": sorted(allowed.intersection(data))})
        return jsonify(_institution_json(row))

    @app.post("/api/v1/institutions/<institution_id>/<action>")
    @require_auth("institutions:write")
    def institution_action(institution_id, action):
        row = _get(InstitutionRegistry, institution_id)
        transitions = {"suspend": "suspended", "reactivate": "active", "archive": "archived", "restore": "pending", "activate": "active", "deactivate": "inactive"}
        if not row or action not in transitions:
            return jsonify({"error": "Institution or action not found"}), 404
        if action == "activate":
            valid_license = db.session.scalar(select(PlatformLicense.id).where(
                PlatformLicense.institution_id == row.id,
                PlatformLicense.status == "active",
                PlatformLicense.expires_on >= date.today(),
            ).limit(1))
            valid_deployment = db.session.scalar(select(DeploymentRegistry.id).where(
                DeploymentRegistry.institution_id == row.id,
                DeploymentRegistry.registration_status == "active",
            ).limit(1))
            if not valid_license or not valid_deployment:
                return jsonify({"error": "Activation requires a current license and a registered deployment"}), 409
        row.status = transitions[action]
        row.archived_at = datetime.now(timezone.utc) if action == "archive" else None
        db.session.commit()
        audit(f"institution.{action}", "institution", row.id)
        return jsonify(_institution_json(row))

    @app.put("/api/v1/institutions/<institution_id>/onboarding")
    @require_auth("institutions:write")
    def onboarding_save(institution_id):
        row = _get(InstitutionRegistry, institution_id)
        if not row or row.status == "archived":
            return jsonify({"error": "Institution not found"}), 404
        data = request.get_json(silent=True) or {}
        step = data.get("step")
        if not isinstance(step, int) or step < 1 or step > 6:
            return jsonify({"error": "Onboarding step must be from 1 to 6"}), 400
        draft = dict(row.onboarding_data or {})
        step_data = data.get("data") or {}
        if _contains_sensitive_key(step_data):
            return jsonify({"error": "Credentials and secrets must not be stored in onboarding data"}), 400
        draft[str(step)] = step_data
        row.onboarding_data = draft
        row.onboarding_step = step
        db.session.commit()
        audit("onboarding.progress_saved", "institution", row.id, metadata={"step": step})
        return jsonify({"institution_id": str(row.id), "onboarding_step": row.onboarding_step})

    @app.route("/api/v1/plans", methods=["GET", "POST"])
    @require_auth("plans:read")
    def plans():
        if request.method == "GET":
            rows = db.session.scalars(select(SubscriptionPlan).order_by(SubscriptionPlan.name)).all()
            return jsonify([_json_model(row, ["id", "code", "name", "description", "price_metadata", "billing_period", "limits", "modules", "license_duration_days", "support_level", "entitlements", "is_active"]) for row in rows])
        if not role_has("plans:write"):
            return jsonify({"error": "Permission denied"}), 403
        data = request.get_json(silent=True) or {}
        if not data.get("code") or not data.get("name"):
            return jsonify({"error": "Plan code and name are required"}), 400
        row = SubscriptionPlan(
            code=str(data["code"]).strip().lower(),
            name=str(data["name"]).strip(),
            description=data.get("description"),
            price_metadata=data.get("price_metadata") or {},
            billing_period=data.get("billing_period", "annual"),
            limits=data.get("limits") or {},
            modules=data.get("modules") or [],
            license_duration_days=int(data.get("license_duration_days", 365)),
            support_level=data.get("support_level", "standard"),
            entitlements=data.get("entitlements") or {},
        )
        db.session.add(row)
        try:
            db.session.flush()
            audit("plan.created", "subscription_plan", row.id, metadata={"code": row.code})
        except Exception:
            db.session.rollback()
            return jsonify({"error": "Plan code already exists or plan is invalid"}), 409
        return jsonify(_json_model(row, ["id", "code", "name", "description", "price_metadata", "billing_period", "limits", "modules", "license_duration_days", "support_level", "entitlements", "is_active"])), 201

    @app.patch("/api/v1/plans/<plan_id>")
    @require_auth("plans:write")
    def plan_update(plan_id):
        row = _get(SubscriptionPlan, plan_id)
        if not row:
            return jsonify({"error": "Plan not found"}), 404
        data = request.get_json(silent=True) or {}
        allowed = {"name", "description", "price_metadata", "billing_period", "limits", "modules", "license_duration_days", "support_level", "entitlements", "is_active"}
        for key in allowed.intersection(data):
            setattr(row, key, data[key])
        db.session.commit()
        audit("plan.updated", "subscription_plan", row.id)
        return jsonify(_json_model(row, ["id", "code", "name", "description", "price_metadata", "billing_period", "limits", "modules", "license_duration_days", "support_level", "entitlements", "is_active"]))

    @app.get("/api/v1/licenses")
    @require_auth("licenses:read")
    def licenses():
        query = db.session.query(PlatformLicense).order_by(PlatformLicense.created_at.desc())
        result, error = _page(query, _license_json)
        return error or jsonify(result)

    @app.post("/api/v1/licenses/issue")
    @require_auth("licenses:write")
    def license_issue():
        data = request.get_json(silent=True) or {}
        institution = _get(InstitutionRegistry, data.get("institution_id"))
        plan = _get(SubscriptionPlan, data.get("plan_id"))
        if not institution or not plan or not plan.is_active:
            return jsonify({"error": "Active institution and plan are required"}), 400
        try:
            expiry = date.fromisoformat(str(data.get("expires_on") or (date.today() + timedelta(days=plan.license_duration_days)).isoformat()))
            if expiry <= date.today():
                raise ValueError("License expiry must be in the future")
            student_limit = int(data.get("student_limit", (plan.limits or {}).get("students", 500)))
            modules = data.get("enabled_modules", plan.modules or [])
            grace_days = int(data.get("grace_days", 7))
            document = _license_document(institution, plan, expiry, student_limit, modules, grace_days)
        except (ValueError, TypeError, RuntimeError) as exc:
            return jsonify({"error": str(exc)}), 400 if isinstance(exc, ValueError) else 503
        license_row = PlatformLicense(
            license_id=document["payload"]["license_id"],
            institution_id=institution.id,
            plan_id=plan.id,
            issued_on=date.today(),
            expires_on=expiry,
            student_limit=student_limit,
            enabled_modules=modules,
            grace_days=grace_days,
            signed_document=document,
        )
        db.session.add(license_row)
        db.session.add(InstitutionSubscription(
            institution_id=institution.id,
            plan_id=plan.id,
            status="active",
            starts_on=date.today(),
            ends_on=expiry,
        ))
        db.session.flush()
        audit("license.issued", "license", license_row.id, metadata={"institution_id": str(institution.id), "license_id": license_row.license_id})
        return jsonify({"license": _license_json(license_row), "download_url": f"/api/v1/licenses/{license_row.id}/download"}), 201

    @app.post("/api/v1/licenses/<license_id>/renew")
    @require_auth("licenses:write")
    def license_renew(license_id):
        old = _get(PlatformLicense, license_id)
        if not old or old.status == "revoked":
            return jsonify({"error": "License not found or revoked"}), 404
        institution = db.session.get(InstitutionRegistry, old.institution_id)
        plan = db.session.get(SubscriptionPlan, old.plan_id)
        data = request.get_json(silent=True) or {}
        try:
            expiry = date.fromisoformat(str(data.get("expires_on") or (date.today() + timedelta(days=plan.license_duration_days)).isoformat()))
            if expiry <= date.today():
                raise ValueError("License expiry must be in the future")
            document = _license_document(institution, plan, expiry, old.student_limit, old.enabled_modules, old.grace_days)
        except (ValueError, RuntimeError) as exc:
            return jsonify({"error": str(exc)}), 400
        renewed = PlatformLicense(
            license_id=document["payload"]["license_id"], institution_id=old.institution_id,
            plan_id=old.plan_id, issued_on=date.today(), expires_on=expiry,
            student_limit=old.student_limit, enabled_modules=old.enabled_modules,
            grace_days=old.grace_days, signed_document=document,
        )
        db.session.add(renewed)
        db.session.commit()
        audit("license.renewed", "license", renewed.id, metadata={"previous_license_id": old.license_id})
        return jsonify(_license_json(renewed)), 201

    @app.post("/api/v1/licenses/<license_id>/revoke")
    @require_auth("licenses:write")
    def license_revoke(license_id):
        row = _get(PlatformLicense, license_id)
        if not row:
            return jsonify({"error": "License not found"}), 404
        row.status = "revoked"
        row.revoked_at = datetime.now(timezone.utc)
        db.session.commit()
        audit("license.revoked", "license", row.id)
        return jsonify(_license_json(row))

    @app.get("/api/v1/licenses/<license_id>/download")
    @require_auth("licenses:read")
    def license_download(license_id):
        row = _get(PlatformLicense, license_id)
        if not row:
            return jsonify({"error": "License not found"}), 404
        return jsonify(row.signed_document)

    @app.route("/api/v1/deployments", methods=["GET", "POST"])
    @require_auth("deployments:read")
    def deployments():
        if request.method == "GET":
            result, error = _page(db.session.query(DeploymentRegistry).order_by(DeploymentRegistry.created_at.desc()), _deployment_json)
            return error or jsonify(result)
        if not role_has("deployments:write"):
            return jsonify({"error": "Permission denied"}), 403
        data = request.get_json(silent=True) or {}
        institution = _get(InstitutionRegistry, data.get("institution_id"))
        installation_id = str(data.get("installation_id") or "").strip()
        if not institution or not installation_id or len(installation_id) > 120:
            return jsonify({"error": "Institution and installation ID are required"}), 400
        credential = secrets.token_urlsafe(32)
        row = DeploymentRegistry(
            institution_id=institution.id,
            installation_id=installation_id,
            deployment_type=str(data.get("deployment_type") or "self_hosted"),
            application_url=data.get("application_url"),
            software_version=data.get("software_version"),
            environment=str(data.get("environment") or "production"),
            update_mode="manual",
            telemetry_enabled=bool(data.get("telemetry_enabled", False)) and current_app.config["TELEMETRY_ENABLED"],
            heartbeat_secret_hash=hashlib.sha256(credential.encode("utf-8")).hexdigest(),
        )
        db.session.add(row)
        try:
            db.session.flush()
            audit("deployment.registered", "deployment", row.id, metadata={"installation_id": row.installation_id})
        except Exception:
            db.session.rollback()
            return jsonify({"error": "Installation ID already registered"}), 409
        return jsonify({"deployment": _deployment_json(row), "heartbeat_credential": credential}), 201

    @app.post("/api/v1/deployments/heartbeat")
    @limiter.limit("60 per hour")
    def deployment_heartbeat():
        installation_id = request.headers.get("X-Installation-ID", "")
        credential = request.headers.get("X-Deployment-Token", "")
        row = db.session.scalar(select(DeploymentRegistry).where(
            DeploymentRegistry.installation_id == installation_id,
            DeploymentRegistry.registration_status == "active",
        ))
        if not row or not hmac.compare_digest(row.heartbeat_secret_hash, hashlib.sha256(credential.encode("utf-8")).hexdigest()):
            return jsonify({"error": "Invalid deployment credentials"}), 401
        if not row.telemetry_enabled or not current_app.config["TELEMETRY_ENABLED"]:
            return jsonify({"error": "Telemetry is disabled"}), 403
        data = request.get_json(silent=True) or {}
        if set(data).difference({"health_status", "software_version", "storage_usage_bytes", "database_connected"}):
            return jsonify({"error": "Heartbeat contains unsupported fields"}), 400
        health_status = str(data.get("health_status") or "unknown")
        if health_status not in {"healthy", "degraded", "unhealthy", "unknown"}:
            return jsonify({"error": "Invalid health status"}), 400
        row.health_status = health_status
        row.software_version = str(data.get("software_version") or row.software_version or "")[:80]
        usage = data.get("storage_usage_bytes")
        row.storage_usage_bytes = int(usage) if isinstance(usage, int) and usage >= 0 else None
        row.database_connected = bool(data.get("database_connected", False))
        row.last_heartbeat_at = datetime.now(timezone.utc)
        db.session.add(DeploymentHeartbeat(
            deployment_id=row.id, health_status=row.health_status,
            software_version=row.software_version, storage_usage_bytes=row.storage_usage_bytes,
            database_connected=row.database_connected,
        ))
        db.session.commit()
        return jsonify({"status": "recorded"})

    @app.get("/api/v1/deployments/<deployment_id>")
    @require_auth("deployments:read")
    def deployment_detail(deployment_id):
        row = _get(DeploymentRegistry, deployment_id)
        if not row:
            return jsonify({"error": "Deployment not found"}), 404
        history = db.session.scalars(select(DeploymentHeartbeat).where(DeploymentHeartbeat.deployment_id == row.id).order_by(DeploymentHeartbeat.created_at.desc()).limit(50)).all()
        return jsonify({"deployment": _deployment_json(row), "health_history": [_json_model(item, ["id", "health_status", "software_version", "storage_usage_bytes", "database_connected", "created_at"]) for item in history]})

    @app.post("/api/v1/deployments/<deployment_id>/revoke")
    @require_auth("deployments:write")
    def deployment_revoke(deployment_id):
        row = _get(DeploymentRegistry, deployment_id)
        if not row:
            return jsonify({"error": "Deployment not found"}), 404
        row.registration_status = "revoked"
        db.session.commit()
        audit("deployment.revoked", "deployment", row.id)
        return jsonify(_deployment_json(row))

    @app.route("/api/v1/releases", methods=["GET", "POST"])
    @require_auth("releases:read")
    def releases():
        if request.method == "GET":
            result, error = _page(db.session.query(SoftwareRelease).order_by(SoftwareRelease.created_at.desc()), _release_json)
            return error or jsonify(result)
        if not role_has("releases:write"):
            return jsonify({"error": "Permission denied"}), 403
        artifact = request.files.get("artifact")
        version = str(request.form.get("version") or "").strip()
        notes = str(request.form.get("release_notes") or "").strip()
        if not artifact or not re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?", version) or not notes:
            return jsonify({"error": "A valid semantic version, release notes, and artifact are required"}), 400
        try:
            key = _signing_key("RELEASE_SIGNING_PRIVATE_KEY_FILE")
        except RuntimeError as exc:
            return jsonify({"error": str(exc)}), 503
        directory = Path(current_app.config["ARTIFACT_DIRECTORY"])
        directory.mkdir(parents=True, exist_ok=True)
        safe_name = secure_filename(artifact.filename or "release.bin") or "release.bin"
        stored_path = directory / f"{uuid4().hex}-{safe_name}"
        digest = hashlib.sha256()
        with stored_path.open("wb") as target:
            while True:
                chunk = artifact.stream.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
                target.write(chunk)
        checksum = digest.hexdigest()
        compatibility = json.loads(request.form.get("compatibility") or "{}")
        manifest = {
            "version": version,
            "sha256": checksum,
            "artifact": safe_name,
            "compatibility": compatibility,
            "requires_migration": request.form.get("requires_migration") == "true",
        }
        signature = base64.b64encode(key.sign(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8"))).decode("ascii")
        row = SoftwareRelease(
            version=version,
            release_notes=notes,
            compatibility=compatibility,
            is_security_update=request.form.get("is_security_update") == "true",
            requires_migration=manifest["requires_migration"],
            artifact_filename=safe_name,
            artifact_path=str(stored_path),
            artifact_sha256=checksum,
            manifest=manifest,
            manifest_signature=signature,
        )
        db.session.add(row)
        try:
            db.session.flush()
            audit("release.created", "release", row.id, metadata={"version": version, "sha256": checksum})
        except Exception:
            db.session.rollback()
            stored_path.unlink(missing_ok=True)
            return jsonify({"error": "Release version already exists"}), 409
        return jsonify(_release_json(row)), 201

    @app.post("/api/v1/releases/<release_id>/publish")
    @require_auth("releases:write")
    def release_publish(release_id):
        row = _get(SoftwareRelease, release_id)
        if not row or row.status != "draft":
            return jsonify({"error": "Draft release not found"}), 404
        if not Path(row.artifact_path).is_file() or hashlib.sha256(Path(row.artifact_path).read_bytes()).hexdigest() != row.artifact_sha256:
            return jsonify({"error": "Release artifact integrity check failed"}), 409
        row.status = "published"
        row.published_at = datetime.now(timezone.utc)
        db.session.add(PlatformNotification(category="release", title=f"Release {row.version} published", body="A signed software release is available.", resource_type="release", resource_id=str(row.id)))
        db.session.commit()
        audit("release.published", "release", row.id, metadata={"version": row.version})
        return jsonify(_release_json(row))

    @app.get("/api/v1/releases/<release_id>/manifest")
    @require_auth("releases:read")
    def release_manifest(release_id):
        row = _get(SoftwareRelease, release_id)
        if not row or row.status != "published":
            return jsonify({"error": "Published release not found"}), 404
        return jsonify({"manifest": row.manifest, "signature": row.manifest_signature})

    @app.get("/api/v1/releases/<release_id>/artifact")
    @require_auth("releases:read")
    def release_artifact(release_id):
        row = _get(SoftwareRelease, release_id)
        if not row or row.status != "published" or not Path(row.artifact_path).is_file():
            return jsonify({"error": "Published artifact not found"}), 404
        if hashlib.sha256(Path(row.artifact_path).read_bytes()).hexdigest() != row.artifact_sha256:
            return jsonify({"error": "Artifact integrity check failed"}), 409
        return send_file(row.artifact_path, as_attachment=True, download_name=row.artifact_filename)

    @app.route("/api/v1/updates", methods=["GET", "POST"])
    @require_auth("updates:read")
    def updates():
        if request.method == "POST":
            if not role_has("updates:write"):
                return jsonify({"error": "Permission denied"}), 403
            data = request.get_json(silent=True) or {}
            deployment = _get(DeploymentRegistry, data.get("deployment_id"))
            release = _get(SoftwareRelease, data.get("release_id"))
            if not deployment or deployment.registration_status != "active" or not release or release.status != "published":
                return jsonify({"error": "Active deployment and published release are required"}), 400
            mode = deployment.update_mode
            scheduled_for = None
            if mode == "manual":
                status = "pending_institution_approval"
            elif mode == "scheduled":
                if not deployment.update_window:
                    return jsonify({"error": "Deployment has no approved update window"}), 409
                try:
                    scheduled_for = datetime.fromisoformat(str(data.get("scheduled_for")))
                    if scheduled_for.tzinfo is None:
                        scheduled_for = scheduled_for.replace(tzinfo=timezone.utc)
                    if scheduled_for <= datetime.now(timezone.utc):
                        raise ValueError
                except (TypeError, ValueError):
                    return jsonify({"error": "Scheduled updates require a future ISO-8601 scheduled_for value"}), 400
                status = "scheduled"
            else:
                status = "ready"
            job = UpdateJob(
                deployment_id=deployment.id,
                release_id=release.id,
                mode=mode,
                status=status,
                scheduled_for=scheduled_for,
            )
            db.session.add(job)
            db.session.flush()
            db.session.add(PlatformNotification(
                category="update",
                title=f"Update {release.version} available",
                body=f"Update prepared for installation {deployment.installation_id}.",
                resource_type="update_job",
                resource_id=str(job.id),
            ))
            audit("update.job_created", "update_job", job.id, metadata={"mode": mode, "release_version": release.version})
            return jsonify(_json_model(job, ["id", "deployment_id", "release_id", "mode", "status", "scheduled_for", "result_details", "created_at"])), 201
        rows = db.session.scalars(select(UpdateJob).order_by(UpdateJob.created_at.desc())).all()
        return jsonify([_json_model(row, ["id", "deployment_id", "release_id", "mode", "status", "scheduled_for", "result_details", "created_at"]) for row in rows])

    @app.post("/api/v1/updates/policies")
    @require_auth("updates:write")
    def update_policy():
        data = request.get_json(silent=True) or {}
        deployment = _get(DeploymentRegistry, data.get("deployment_id"))
        mode = data.get("mode")
        if not deployment or mode not in {"manual", "scheduled", "automatic"}:
            return jsonify({"error": "Valid deployment and update mode are required"}), 400
        deployment.update_mode = mode
        deployment.update_window = str(data.get("update_window") or "")[:120] or None
        db.session.commit()
        audit("update.policy_changed", "deployment", deployment.id, metadata={"mode": mode})
        return jsonify(_deployment_json(deployment))

    @app.get("/api/v1/update-agent/poll")
    @limiter.limit("60 per hour")
    def update_agent_poll():
        installation_id = request.headers.get("X-Installation-ID", "")
        credential = request.headers.get("X-Deployment-Token", "")
        deployment = db.session.scalar(select(DeploymentRegistry).where(DeploymentRegistry.installation_id == installation_id, DeploymentRegistry.registration_status == "active"))
        if not deployment or not hmac.compare_digest(deployment.heartbeat_secret_hash, hashlib.sha256(credential.encode("utf-8")).hexdigest()):
            return jsonify({"error": "Invalid deployment credentials"}), 401
        job = db.session.scalar(select(UpdateJob).where(
            UpdateJob.deployment_id == deployment.id,
            UpdateJob.status.in_(["pending_institution_approval", "scheduled", "ready", "approved"]),
        ).order_by(UpdateJob.created_at.asc()))
        if not job:
            return jsonify({"update_available": False})
        if job.mode == "scheduled" and (not job.scheduled_for or job.scheduled_for > datetime.now(timezone.utc)):
            return jsonify({"update_available": False, "scheduled_for": job.scheduled_for.isoformat() if job.scheduled_for else None})
        release = db.session.get(SoftwareRelease, job.release_id)
        if not release or release.status != "published":
            return jsonify({"error": "Published release not found"}), 404
        job_details = dict(job.result_details or {})
        job_details["last_polled_at"] = datetime.now(timezone.utc).isoformat()
        job.result_details = job_details
        db.session.commit()
        return jsonify({
            "update_available": True,
            "mode": job.mode,
            "requires_institution_approval": job.mode == "manual" and job.status == "pending_institution_approval",
            "manifest": release.manifest,
            "signature": release.manifest_signature,
            "update_job_id": str(job.id),
            "release_id": str(release.id),
            "artifact_url": f"/api/v1/update-agent/artifacts/{release.id}",
        })

    @app.post("/api/v1/update-agent/jobs/<job_id>/approve")
    @limiter.limit("30 per hour")
    def update_agent_approve(job_id):
        installation_id = request.headers.get("X-Installation-ID", "")
        credential = request.headers.get("X-Deployment-Token", "")
        deployment = db.session.scalar(select(DeploymentRegistry).where(
            DeploymentRegistry.installation_id == installation_id,
            DeploymentRegistry.registration_status == "active",
        ))
        if not deployment or not hmac.compare_digest(deployment.heartbeat_secret_hash, hashlib.sha256(credential.encode("utf-8")).hexdigest()):
            return jsonify({"error": "Invalid deployment credentials"}), 401
        job = _get(UpdateJob, job_id)
        if not job or job.deployment_id != deployment.id or job.mode != "manual" or job.status != "pending_institution_approval":
            return jsonify({"error": "Manual update approval is not available"}), 409
        job.status = "approved"
        db.session.commit()
        audit("update.institution_approved", "update_job", job.id, metadata={"installation_id": installation_id})
        return jsonify({"status": job.status})

    @app.post("/api/v1/update-agent/jobs/<job_id>/report")
    @limiter.limit("30 per hour")
    def update_agent_report(job_id):
        installation_id = request.headers.get("X-Installation-ID", "")
        credential = request.headers.get("X-Deployment-Token", "")
        deployment = db.session.scalar(select(DeploymentRegistry).where(
            DeploymentRegistry.installation_id == installation_id,
            DeploymentRegistry.registration_status == "active",
        ))
        if not deployment or not hmac.compare_digest(deployment.heartbeat_secret_hash, hashlib.sha256(credential.encode("utf-8")).hexdigest()):
            return jsonify({"error": "Invalid deployment credentials"}), 401
        job = _get(UpdateJob, job_id)
        data = request.get_json(silent=True) or {}
        status = data.get("status")
        if not job or job.deployment_id != deployment.id or status not in {"installing", "succeeded", "failed"}:
            return jsonify({"error": "Invalid update job or report status"}), 400
        allowed = {"stage", "error_code", "backup_verified", "health_check"}
        if set(data).difference({"status"} | allowed):
            return jsonify({"error": "Update report contains unsupported fields"}), 400
        if status == "installing":
            eligible = job.status == "installing" or (
                job.status == "approved" if job.mode == "manual" else (
                job.status == "ready" if job.mode == "automatic" else (
                    job.status == "scheduled" and job.scheduled_for and job.scheduled_for <= datetime.now(timezone.utc)
                )
                )
            )
        else:
            eligible = job.status == "installing"
        if not eligible:
            return jsonify({"error": "Update job is not in a state that accepts this report"}), 409
        if "stage" in data and data["stage"] not in {"precheck", "backup", "download", "install", "migration", "restart", "health_check", "rollback"}:
            return jsonify({"error": "Invalid update stage"}), 400
        if "error_code" in data and (not isinstance(data["error_code"], str) or not re.fullmatch(r"[A-Z0-9_]{1,60}", data["error_code"])):
            return jsonify({"error": "Invalid update error code"}), 400
        if any(key in data and not isinstance(data[key], bool) for key in ("backup_verified", "health_check")):
            return jsonify({"error": "Health and backup report fields must be boolean"}), 400
        job.status = status
        job.result_details = {key: data[key] for key in allowed.intersection(data)}
        db.session.commit()
        audit(f"update.{status}", "update_job", job.id, metadata={"installation_id": installation_id})
        if status == "failed":
            db.session.add(PlatformNotification(
                category="update",
                title="Update failed",
                body=f"An update failed for installation {installation_id}.",
                resource_type="update_job",
                resource_id=str(job.id),
            ))
            db.session.commit()
        return jsonify({"status": job.status})

    @app.get("/api/v1/update-agent/artifacts/<release_id>")
    @limiter.limit("30 per hour")
    def update_agent_artifact(release_id):
        installation_id = request.headers.get("X-Installation-ID", "")
        credential = request.headers.get("X-Deployment-Token", "")
        deployment = db.session.scalar(select(DeploymentRegistry).where(
            DeploymentRegistry.installation_id == installation_id,
            DeploymentRegistry.registration_status == "active",
        ))
        if not deployment or not hmac.compare_digest(deployment.heartbeat_secret_hash, hashlib.sha256(credential.encode("utf-8")).hexdigest()):
            return jsonify({"error": "Invalid deployment credentials"}), 401
        release = _get(SoftwareRelease, release_id)
        if not release or release.status != "published" or not Path(release.artifact_path).is_file():
            return jsonify({"error": "Published artifact not found"}), 404
        authorized_job = db.session.scalar(select(UpdateJob).where(
            UpdateJob.deployment_id == deployment.id,
            UpdateJob.release_id == release.id,
            UpdateJob.status.in_(["ready", "approved", "installing", "scheduled"]),
        ))
        scheduled_and_ready = authorized_job and authorized_job.mode == "scheduled" and authorized_job.scheduled_for and authorized_job.scheduled_for <= datetime.now(timezone.utc)
        if not authorized_job or (authorized_job.status == "scheduled" and not scheduled_and_ready):
            return jsonify({"error": "No authorized update job for this deployment"}), 403
        if hashlib.sha256(Path(release.artifact_path).read_bytes()).hexdigest() != release.artifact_sha256:
            return jsonify({"error": "Artifact integrity check failed"}), 409
        return send_file(release.artifact_path, as_attachment=True, download_name=release.artifact_filename)

    @app.route("/api/v1/support/tickets", methods=["GET", "POST"])
    @require_auth("support:read")
    def tickets():
        if request.method == "GET":
            query = db.session.query(SupportTicket).order_by(SupportTicket.created_at.desc())
            if request.args.get("institution_id"):
                query = query.filter(SupportTicket.institution_id == _uuid(request.args["institution_id"]))
            if request.args.get("status"):
                query = query.filter(SupportTicket.status == request.args["status"])
            result, error = _page(query, _ticket_json)
            return error or jsonify(result)
        data = request.get_json(silent=True) or {}
        institution = _get(InstitutionRegistry, data.get("institution_id"))
        if not institution or not data.get("subject") or not data.get("description"):
            return jsonify({"error": "Institution, subject and description are required"}), 400
        row = SupportTicket(
            ticket_code=f"SUP-{date.today():%y%m%d}-{uuid4().hex[:6].upper()}",
            institution_id=institution.id,
            subject=str(data["subject"]).strip()[:240],
            description=str(data["description"]).strip(),
            priority=data.get("priority", "normal"),
            category=data.get("category", "general"),
        )
        db.session.add(row)
        db.session.flush()
        db.session.add(PlatformNotification(category="support", title=f"New ticket {row.ticket_code}", body=row.subject, resource_type="support_ticket", resource_id=str(row.id)))
        audit("support.ticket_created", "support_ticket", row.id)
        return jsonify(_ticket_json(row)), 201

    @app.patch("/api/v1/support/tickets/<ticket_id>")
    @require_auth("support:write")
    def ticket_update(ticket_id):
        row = _get(SupportTicket, ticket_id)
        if not row:
            return jsonify({"error": "Ticket not found"}), 404
        data = request.get_json(silent=True) or {}
        if "status" in data and data["status"] not in {"open", "in_progress", "waiting_institution", "resolved", "closed"}:
            return jsonify({"error": "Invalid ticket status"}), 400
        if "status" in data:
            row.status = data["status"]
        if "assigned_user_id" in data:
            assigned = _get(PlatformUser, data["assigned_user_id"]) if data["assigned_user_id"] else None
            if data["assigned_user_id"] and not assigned:
                return jsonify({"error": "Assigned platform user not found"}), 400
            row.assigned_user_id = assigned.id if assigned else None
        if "resolution_details" in data:
            row.resolution_details = str(data["resolution_details"])[:10000]
        db.session.commit()
        audit("support.ticket_updated", "support_ticket", row.id, metadata={"fields": sorted(data.keys())})
        return jsonify(_ticket_json(row))

    @app.post("/api/v1/support/tickets/<ticket_id>/messages")
    @require_auth("support:write")
    def ticket_message(ticket_id):
        row = _get(SupportTicket, ticket_id)
        data = request.get_json(silent=True) or {}
        if not row or not str(data.get("body") or "").strip():
            return jsonify({"error": "Ticket and message body are required"}), 400
        visibility = data.get("visibility", "internal")
        if visibility not in {"internal", "institution"}:
            return jsonify({"error": "Invalid message visibility"}), 400
        message = SupportMessage(ticket_id=row.id, author_user_id=request_platform_user().id, body=str(data["body"]).strip()[:10000], visibility=visibility)
        db.session.add(message)
        db.session.commit()
        audit("support.message_added", "support_ticket", row.id, metadata={"visibility": visibility})
        return jsonify(_json_model(message, ["id", "ticket_id", "author_user_id", "body", "visibility", "created_at"])), 201

    @app.route("/api/v1/platform-backups", methods=["GET", "POST"])
    @require_auth()
    def platform_backups():
        actor = request_platform_user()
        if actor.role != "SUPER_MANAGER":
            return jsonify({"error": "Only Super Managers may manage platform backups"}), 403
        if request.method == "GET":
            rows = db.session.scalars(
                select(PlatformBackupRecord).order_by(PlatformBackupRecord.created_at.desc())
            ).all()
            return jsonify(
                [
                    _json_model(
                        row,
                        [
                            "id",
                            "backup_type",
                            "file_path",
                            "status",
                            "size_bytes",
                            "sha256",
                            "error_message",
                            "created_at",
                        ],
                    )
                    for row in rows
                ]
            )

        data = request.get_json(silent=True) or {}
        backup_type = str(data.get("backup_type") or "").strip().lower()
        if backup_type not in {"database", "artifacts"}:
            return jsonify({"error": "backup_type must be database or artifacts"}), 400
        encryption_key = current_app.config.get("PLATFORM_BACKUP_ENCRYPTION_KEY")
        if not encryption_key:
            return jsonify({"error": "PLATFORM_BACKUP_ENCRYPTION_KEY is not configured"}), 503
        try:
            Fernet(encryption_key.encode("ascii"))
        except (UnicodeEncodeError, ValueError):
            return jsonify({"error": "PLATFORM_BACKUP_ENCRYPTION_KEY is invalid"}), 503

        directory = Path(current_app.config["PLATFORM_BACKUP_DIRECTORY"])
        directory.mkdir(parents=True, exist_ok=True)
        record = PlatformBackupRecord(
            backup_type=backup_type,
            file_path=str(directory / f"{backup_type}-{uuid4().hex}.pending"),
            status="started",
            created_by_id=actor.id,
        )
        db.session.add(record)
        db.session.commit()
        try:
            if backup_type == "database":
                database_url = current_app.config["SQLALCHEMY_DATABASE_URI"]
                parsed = make_url(database_url)
                if parsed.get_backend_name() != "postgresql":
                    raise RuntimeError("Platform database backups require PostgreSQL")
                dump_path = directory / f"{record.id}-platform.dump"
                env = os.environ.copy()
                if parsed.password:
                    env["PGPASSWORD"] = parsed.password
                command = [
                    "pg_dump",
                    "-h",
                    parsed.host or "127.0.0.1",
                    "-p",
                    str(parsed.port or 5432),
                    "-U",
                    parsed.username or "",
                    "-d",
                    parsed.database or "",
                    "-Fc",
                    "-f",
                    str(dump_path),
                ]
                subprocess.run(command, env=env, check=True, timeout=3600)
                plaintext = dump_path.read_bytes()
                dump_path.unlink(missing_ok=True)
            else:
                artifact_directory = Path(current_app.config["ARTIFACT_DIRECTORY"])
                artifact_directory.mkdir(parents=True, exist_ok=True)
                archive_bytes = tempfile.SpooledTemporaryFile(max_size=64 * 1024 * 1024)
                with tarfile.open(fileobj=archive_bytes, mode="w") as archive:
                    for artifact in artifact_directory.rglob("*"):
                        if artifact.is_file():
                            archive.add(artifact, arcname=artifact.relative_to(artifact_directory).as_posix())
                archive_bytes.seek(0)
                plaintext = archive_bytes.read()
                archive_bytes.close()

            cipher = Fernet(encryption_key.encode("ascii"))
            encrypted = cipher.encrypt(plaintext)
            final_path = directory / (
                f"{record.id}-platform-{backup_type}.enc"
            )
            final_path.write_bytes(encrypted)
            digest = hashlib.sha256(encrypted).hexdigest()
            record.file_path = str(final_path)
            record.status = "completed"
            record.size_bytes = len(encrypted)
            record.sha256 = digest
            db.session.commit()
            audit(
                "platform.backup_completed",
                "platform_backup",
                record.id,
                metadata={"backup_type": backup_type, "sha256": digest},
            )
        except Exception as exc:
            record.status = "failed"
            record.error_message = str(exc)[:1000]
            db.session.commit()
            audit(
                "platform.backup_failed",
                "platform_backup",
                record.id,
                result="failed",
                metadata={"backup_type": backup_type},
            )
            current_app.logger.exception("Platform backup failed")
            return jsonify({"error": "Platform backup failed"}), 500
        return jsonify(
            _json_model(
                record,
                ["id", "backup_type", "file_path", "status", "size_bytes", "sha256", "created_at"],
            )
        ), 201


    @app.get("/api/v1/platform-backups/<backup_id>/verify")
    @require_auth()
    def platform_backup_verify(backup_id):
        actor = request_platform_user()
        if actor.role != "SUPER_MANAGER":
            return jsonify({"error": "Only Super Managers may verify platform backups"}), 403
        record = _get(PlatformBackupRecord, backup_id)
        if not record:
            return jsonify({"error": "Backup not found"}), 404
        path = Path(record.file_path)
        if not path.is_file():
            return jsonify({"error": "Backup file not found"}), 404
        encrypted = path.read_bytes()
        if record.sha256 and hashlib.sha256(encrypted).hexdigest() != record.sha256:
            return jsonify({"valid": False, "error": "SHA-256 mismatch"}), 409
        encryption_key = current_app.config.get("PLATFORM_BACKUP_ENCRYPTION_KEY")
        if not encryption_key:
            return jsonify({"valid": False, "error": "Encryption key not configured"}), 503
        try:
            plaintext = Fernet(encryption_key.encode("ascii")).decrypt(encrypted)
        except Exception:
            return jsonify({"valid": False, "error": "Encrypted backup could not be decrypted"}), 409
        if record.backup_type == "database":
            valid = plaintext.startswith(b"PGDMP")
        else:
            valid = True
        return jsonify(
            {
                "valid": valid,
                "backup_id": str(record.id),
                "size_bytes": len(encrypted),
                "sha256": record.sha256,
            }
        ), 200


    @app.get("/api/v1/platform-users")
    @require_auth()
    def platform_users():
        if not role_has("users:manage"):
            return jsonify({"error": "Permission denied"}), 403
        rows = db.session.scalars(select(PlatformUser).order_by(PlatformUser.created_at.desc())).all()
        return jsonify([_json_model(row, ["id", "email", "full_name", "role", "is_active", "last_login_at", "created_at"]) for row in rows])

    @app.route("/api/v1/platform-roles", methods=["GET", "PATCH"])
    @require_auth()
    def platform_roles():
        actor = request_platform_user()
        if actor.role != "SUPER_MANAGER":
            return jsonify({"error": "Only Super Managers may manage platform roles"}), 403
        if request.method == "GET":
            _seed_rbac()
            rows = db.session.scalars(select(PlatformRole).order_by(PlatformRole.code)).all()
            return jsonify([_json_model(row, ["id", "code", "name", "description", "permissions", "is_system"]) for row in rows])
        data = request.get_json(silent=True) or {}
        role = db.session.scalar(select(PlatformRole).where(PlatformRole.code == data.get("code")))
        if not role or role.code == "SUPER_MANAGER":
            return jsonify({"error": "Role not found or immutable"}), 404
        submitted = data.get("permissions")
        known = {item.code for item in db.session.scalars(select(PlatformPermission)).all()}
        if not isinstance(submitted, list) or any(item not in known for item in submitted):
            return jsonify({"error": "Role permissions contain an unknown permission"}), 400
        role.permissions = sorted(set(submitted))
        db.session.commit()
        audit("platform_role.permissions_changed", "platform_role", role.id, metadata={"role": role.code, "permissions": role.permissions})
        return jsonify(_json_model(role, ["id", "code", "name", "description", "permissions", "is_system"]))

    @app.post("/api/v1/platform-users")
    @require_auth()
    def platform_user_create():
        if request_platform_user().role != "SUPER_MANAGER":
            return jsonify({"error": "Only Super Managers may create platform users"}), 403
        data = request.get_json(silent=True) or {}
        email = str(data.get("email") or "").strip().lower()
        name = str(data.get("full_name") or "").strip()
        password = str(data.get("password") or "")
        role = str(data.get("role") or "")
        if not email or not name or len(password) < 14 or role not in ROLES:
            return jsonify({"error": "Valid email, name, role and a password of at least 14 characters are required"}), 400
        if role == "SUPER_MANAGER" and request_platform_user().role != "SUPER_MANAGER":
            return jsonify({"error": "Only Super Managers may assign that role"}), 403
        mfa_secret = base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")
        recovery_codes, recovery_hashes = new_recovery_codes()
        user = PlatformUser(
            email=email, full_name=name,
            password_hash=bcrypt.generate_password_hash(password).decode("utf-8"),
            role=role, mfa_secret_encrypted=encrypt_mfa_secret(mfa_secret),
            recovery_code_hashes=recovery_hashes,
        )
        db.session.add(user)
        try:
            db.session.flush()
            audit("platform_user.created", "platform_user", user.id, metadata={"role": role})
        except Exception:
            db.session.rollback()
            return jsonify({"error": "Email already registered"}), 409
        return jsonify({"user": _json_model(user, ["id", "email", "full_name", "role", "is_active", "created_at"]), "mfa_setup": {"secret": mfa_secret, "otpauth_uri": f"otpauth://totp/EduNexus%20Platform:{email}?secret={mfa_secret}&issuer=EduNexus%20Platform"}, "recovery_codes": recovery_codes}), 201

    @app.patch("/api/v1/platform-users/<user_id>")
    @require_auth()
    def platform_user_update(user_id):
        actor = request_platform_user()
        if actor.role != "SUPER_MANAGER":
            return jsonify({"error": "Only Super Managers may change platform users"}), 403
        user = _get(PlatformUser, user_id)
        data = request.get_json(silent=True) or {}
        if not user:
            return jsonify({"error": "Platform user not found"}), 404
        if user.role == "SUPER_MANAGER" and data.get("role") not in (None, "SUPER_MANAGER"):
            other = db.session.scalar(select(func.count()).select_from(PlatformUser).where(PlatformUser.role == "SUPER_MANAGER", PlatformUser.is_active.is_(True), PlatformUser.id != user.id))
            if not other:
                return jsonify({"error": "Cannot demote the last active Super Manager"}), 409
        if "role" in data:
            if data["role"] not in ROLES:
                return jsonify({"error": "Invalid platform role"}), 400
            user.role = data["role"]
        if "is_active" in data:
            user.is_active = bool(data["is_active"])
            if not user.is_active:
                db.session.query(PlatformSession).filter_by(user_id=user.id, revoked_at=None).update({"revoked_at": datetime.now(timezone.utc)})
        if data.get("new_password"):
            password = str(data["new_password"])
            if len(password) < 14:
                return jsonify({"error": "Password must be at least 14 characters"}), 400
            user.password_hash = bcrypt.generate_password_hash(password).decode("utf-8")
            db.session.query(PlatformSession).filter_by(user_id=user.id, revoked_at=None).update({"revoked_at": datetime.now(timezone.utc)})
        db.session.commit()
        audit("platform_user.updated", "platform_user", user.id, metadata={"fields": sorted(data.keys())})
        return jsonify(_json_model(user, ["id", "email", "full_name", "role", "is_active", "last_login_at", "created_at"]))

    @app.get("/api/v1/audit-logs")
    @require_auth()
    def audit_logs():
        user = request_platform_user()
        if user.role != "SUPER_MANAGER":
            return jsonify({"error": "Permission denied"}), 403
        result, error = _page(db.session.query(PlatformAuditLog).order_by(PlatformAuditLog.created_at.desc()), lambda row: _json_model(row, ["id", "actor_id", "actor_role", "action", "resource_type", "resource_id", "result", "ip_address", "sanitized_metadata", "created_at"]))
        return error or jsonify(result)

    @app.route("/api/v1/notifications", methods=["GET", "PATCH"])
    @require_auth()
    def notifications():
        if request.method == "GET":
            rows = db.session.scalars(select(PlatformNotification).order_by(PlatformNotification.created_at.desc()).limit(100)).all()
            return jsonify([_json_model(row, ["id", "category", "title", "body", "resource_type", "resource_id", "read_at", "created_at"]) for row in rows])
        data = request.get_json(silent=True) or {}
        row = _get(PlatformNotification, data.get("id"))
        if not row:
            return jsonify({"error": "Notification not found"}), 404
        row.read_at = datetime.now(timezone.utc)
        db.session.commit()
        return jsonify({"status": "read"})

    app.cli.add_command(bootstrap_super_manager)
    return app


def request_platform_user():
    return getattr(g, "platform_user", None)


def g_user_id():
    user = request_platform_user()
    return user.id if user else None


def role_has(permission):
    user = request_platform_user()
    if not user:
        return False
    permissions = effective_permissions(user.role)
    return "*" in permissions or permission in permissions


@click.command("bootstrap-super-manager")
@with_appcontext
@click.option("--email", prompt=True)
@click.option("--full-name", prompt="Full name")
def bootstrap_super_manager(email, full_name):
    """Create the initial platform owner; password is prompted securely."""
    if db.session.scalar(select(func.count()).select_from(PlatformUser)):
        raise click.ClickException("Platform users already exist; bootstrap is disabled.")
    _seed_rbac()
    password = click.prompt("Password (minimum 14 characters)", hide_input=True, confirmation_prompt=True)
    if len(password) < 14:
        raise click.ClickException("Password must contain at least 14 characters.")
    secret = base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")
    recovery_codes, hashes = new_recovery_codes()
    user = PlatformUser(
        email=email.strip().lower(),
        full_name=full_name.strip(),
        password_hash=bcrypt.generate_password_hash(password).decode("utf-8"),
        role="SUPER_MANAGER",
        mfa_secret_encrypted=encrypt_mfa_secret(secret),
        recovery_code_hashes=hashes,
    )
    db.session.add(user)
    db.session.commit()
    click.echo("Super Manager created. Configure this TOTP URI in an authenticator now:")
    click.echo(f"otpauth://totp/EduNexus%20Platform:{email}?secret={secret}&issuer=EduNexus%20Platform")
    click.echo("Save these one-time recovery codes in a secure password manager:")
    click.echo("\n".join(recovery_codes))
    click.echo("The TOTP secret and recovery codes will not be shown again.")


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5100")))
