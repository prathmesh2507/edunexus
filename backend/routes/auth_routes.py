"""Institutional PostgreSQL authentication and account lifecycle routes."""

from datetime import datetime, timedelta, timezone
import re
from uuid import uuid4

from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import (
    get_jwt,
    get_jwt_identity,
    jwt_required,
)

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from extensions import bcrypt, db, limiter
from middleware.auth_middleware import jwt_required_custom
from models.relational import (
    AuditEvent,
    ManagerInvitationAcceptance,
    Organization,
    PasswordResetToken,
    User,
)
from services.auth_service import (
    authenticate as authenticate_relational,
    find_user as find_relational_user,
    issue_tokens as issue_relational_tokens,
    revoke_access_session as revoke_relational_session,
    revoke_user_sessions as revoke_relational_user_sessions,
    rotate_refresh_token,
    serialize_user as serialize_relational_user,
)
from services.account_lifecycle import (
    consume_account_token,
    issue_account_token,
    send_account_action_email,
)
from services.manager_invitation import (
    check_central_invitation_status,
    report_manager_invitation_accepted,
    validate_manager_invitation,
    verify_signed_invitation,
)
from services.institutional_mfa import (
    consume_recovery_code,
    decrypt_secret,
    encrypt_secret,
    generate_secret,
    new_recovery_codes,
    verify_totp,
)

auth_bp = Blueprint("auth", __name__)
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _use_postgres():
    return (
        current_app.config.get("DATABASE_BACKEND") == "postgres"
        and bool(current_app.config.get("SQLALCHEMY_DATABASE_URI"))
    )


def _find_relational_user_for_update(email):
    return db.session.scalars(
        select(User).where(User.email == email).with_for_update()
    ).first()


def _record_account_action(user, action, outcome):
    db.session.add(
        AuditEvent(
            organization_id=user.organization_id,
            actor_id=None,
            action=action,
            outcome=outcome,
            resource_type="user",
            resource_id=str(user.id),
            event_details={},
        )
    )


@auth_bp.route("/register", methods=["POST"])
def register():
    return jsonify(
        {
            "error": "Public registration is disabled. Ask your institution Manager for an account invitation."
        }
    ), 403


def _request_account_action(purpose):
    if not _use_postgres():
        return jsonify({"error": "Account actions require PostgreSQL"}), 503
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required"}), 400
    email = data.get("email")
    if not isinstance(email, str) or not _EMAIL_PATTERN.fullmatch(email.strip()):
        return jsonify({"error": "A valid email address is required"}), 422
    email = email.strip().lower()
    user = db.session.scalars(
        select(User)
        .where(func.lower(User.email) == email)
        .with_for_update()
    ).first()
    should_send = bool(
        user
        and (
            (purpose == "activation" and not user.is_active)
            or (
                purpose == "email_verification"
                and user.is_active
                and user.email_verified_at is None
            )
            or (purpose == "password_reset" and user.is_active)
        )
    )
    if should_send:
        try:
            lifetime = current_app.config["ACCOUNT_ACTION_TTL_SECONDS"][purpose]
            token = issue_account_token(
                user,
                purpose,
                timedelta(seconds=lifetime),
            )
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception(
                "Account action token could not be issued",
                extra={"purpose": purpose},
            )
            return jsonify({"error": "Account action request is unavailable"}), 503
        try:
            send_account_action_email(user, token, purpose)
        except Exception:
            current_app.logger.exception(
                "Account action email delivery failed",
                extra={"purpose": purpose},
            )
    else:
        db.session.rollback()
    return jsonify(
        {
            "message": (
                "If the account is eligible, an email with further instructions "
                "will be sent."
            )
        }
    ), 202


@auth_bp.post("/activation/request")
@limiter.limit("3 per hour")
def request_activation():
    return _request_account_action("activation")


@auth_bp.post("/email-verification/request")
@limiter.limit("3 per hour")
def request_email_verification():
    return _request_account_action("email_verification")


@auth_bp.post("/password-reset/request")
@limiter.limit("3 per hour")
def request_password_reset():
    return _request_account_action("password_reset")


def _consume_account_action(data, purpose):
    token = data.get("token")
    user, record = consume_account_token(token, purpose)
    if not user:
        db.session.commit() if record else db.session.rollback()
        return None
    return user


@auth_bp.post("/account/activate")
@limiter.limit("5 per hour")
def activate_account():
    if not _use_postgres():
        return jsonify({"error": "Account activation requires PostgreSQL"}), 503
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required"}), 400
    password = data.get("password")
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        return jsonify({"error": "Password must be between 12 and 128 characters"}), 422
    try:
        user = _consume_account_action(data, "activation")
        if not user or user.is_active:
            db.session.rollback()
            return jsonify({"error": "Activation link is invalid or expired"}), 400
        password_hash = bcrypt.generate_password_hash(password)
        user.password_hash = (
            password_hash.decode("utf-8")
            if isinstance(password_hash, bytes)
            else password_hash
        )
        user.is_active = True
        user.email_verified_at = datetime.now(timezone.utc)
        _record_account_action(user, "account.activated", "success")
        db.session.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used.is_(False),
            )
            .values(used=True)
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Account activation failed")
        return jsonify({"error": "Account activation failed"}), 500
    return jsonify({"status": "activated", "message": "Account activated. You can now sign in."}), 200


@auth_bp.post("/email-verification/confirm")
@limiter.limit("5 per hour")
def confirm_email_verification():
    if not _use_postgres():
        return jsonify({"error": "Email verification requires PostgreSQL"}), 503
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required"}), 400
    try:
        user = _consume_account_action(data, "email_verification")
        if not user or not user.is_active or user.email_verified_at is not None:
            db.session.rollback()
            return jsonify({"error": "Verification link is invalid or expired"}), 400
        user.email_verified_at = datetime.now(timezone.utc)
        _record_account_action(user, "account.email_verified", "success")
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Email verification failed")
        return jsonify({"error": "Email verification failed"}), 500
    return jsonify({"status": "verified"}), 200


@auth_bp.post("/password-reset/confirm")
@limiter.limit("5 per hour")
def confirm_password_reset():
    if not _use_postgres():
        return jsonify({"error": "Password recovery requires PostgreSQL"}), 503
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required"}), 400
    password = data.get("password")
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        return jsonify({"error": "Password must be between 12 and 128 characters"}), 422
    try:
        user = _consume_account_action(data, "password_reset")
        if not user or not user.is_active:
            db.session.rollback()
            return jsonify({"error": "Password reset link is invalid or expired"}), 400
        password_hash = bcrypt.generate_password_hash(password)
        user.password_hash = (
            password_hash.decode("utf-8")
            if isinstance(password_hash, bytes)
            else password_hash
        )
        revoke_relational_user_sessions(user.id)
        _record_account_action(user, "account.password_reset", "success")
        db.session.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used.is_(False),
            )
            .values(used=True)
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Password reset failed")
        return jsonify({"error": "Password reset failed"}), 500
    return jsonify({"status": "password_reset"}), 200


@auth_bp.post("/invitations/accept")
@limiter.limit("5 per hour")
def accept_manager_invitation():
    if not _use_postgres():
        return jsonify({"error": "Signed Manager invitations require PostgreSQL"}), 503

    data = request.get_json(silent=True) or {}
    token = data.get("invitation")
    full_name = data.get("full_name")
    password = data.get("password")
    if (
        not isinstance(token, str)
        or not isinstance(full_name, str)
        or not isinstance(password, str)
        or not full_name.strip()
        or len(password) < 12
    ):
        return jsonify(
            {"error": "Invitation, full name, and a password of at least 12 characters are required"}
        ), 422

    institution_id = current_app.config.get("INSTITUTION_ID")
    if not institution_id:
        return jsonify({"error": "Institution identity is not configured"}), 503
    try:
        payload = verify_signed_invitation(
            token,
            current_app.config.get("MANAGER_INVITATION_SIGNING_PUBLIC_KEY_FILE"),
        )
        validate_manager_invitation(payload, institution_id)
    except RuntimeError:
        current_app.logger.exception("Manager invitation verification is not configured")
        return jsonify({"error": "Invitation verification is unavailable"}), 503
    except ValueError:
        return jsonify({"error": "Invitation is invalid, expired, or for another institution"}), 401

    central_status = check_central_invitation_status(
        current_app.config.get("CONTROL_PLANE_URL"),
        token,
    )
    control_plane_url = current_app.config.get("CONTROL_PLANE_URL")
    if control_plane_url and central_status is None:
        current_app.logger.warning(
            "Control plane was unavailable during Manager invitation acceptance; "
            "continuing with offline signature and local replay checks"
        )
    elif control_plane_url and central_status != "active":
        return jsonify({"error": "Invitation is no longer active"}), 401

    email = payload["email"].strip().lower()
    existing_acceptance = db.session.get(
        ManagerInvitationAcceptance,
        payload["invitation_id"],
    )
    if existing_acceptance:
        return jsonify({"error": "Invitation has already been accepted"}), 409
    if db.session.scalars(select(Organization.id).limit(1)).first():
        return jsonify({"error": "Installation is already initialized"}), 409
    if db.session.scalars(
        select(User.id).where(func.lower(User.email) == email).limit(1)
    ).first():
        return jsonify({"error": "Manager email already exists in this installation"}), 409

    slug = payload["institution_slug"]
    if (
        len(slug) > 100
        or slug != slug.lower()
        or any(character not in "abcdefghijklmnopqrstuvwxyz0123456789-" for character in slug)
        or slug.startswith("-")
        or slug.endswith("-")
    ):
        return jsonify({"error": "Invitation has invalid institution details"}), 401

    password_hash = bcrypt.generate_password_hash(password)
    if isinstance(password_hash, bytes):
        password_hash = password_hash.decode("utf-8")
    try:
        mfa_secret = generate_secret()
        encrypted_mfa_secret = encrypt_secret(mfa_secret)
        recovery_codes, recovery_code_hashes = new_recovery_codes()
    except RuntimeError:
        current_app.logger.exception("Institutional MFA encryption is not configured")
        return jsonify({"error": "Manager MFA enrollment is unavailable"}), 503
    organization = Organization(
        name=payload["institution_name"][:200],
        slug=slug,
        institution_type=payload["institution_type"][:80],
        status="active",
        contact_email=email,
    )
    manager = User(
        organization_id=None,
        public_id=f"MGR-{uuid4().hex[:12].upper()}",
        email=email,
        password_hash=password_hash,
        full_name=full_name.strip()[:200],
        role="Manager",
        is_active=True,
        profile={"onboarding_completed": False},
        pending_mfa_secret_encrypted=encrypted_mfa_secret,
        recovery_code_hashes=recovery_code_hashes,
        email_verified_at=datetime.now(timezone.utc),
    )
    try:
        db.session.add(organization)
        db.session.flush()
        manager.organization_id = organization.id
        db.session.add(manager)
        db.session.flush()
        db.session.add(
            ManagerInvitationAcceptance(
                invitation_id=payload["invitation_id"],
                institution_id=str(institution_id),
                organization_id=organization.id,
                manager_user_id=manager.id,
                invited_email=email,
                expires_at=datetime.fromtimestamp(
                    int(payload["expires_at"]),
                    timezone.utc,
                ),
            )
        )
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Invitation was already used or institution setup conflicts"}), 409
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Manager invitation acceptance failed")
        return jsonify({"error": "Invitation acceptance failed"}), 500
    if control_plane_url and not report_manager_invitation_accepted(
        control_plane_url,
        token,
    ):
        current_app.logger.warning(
            "Manager invitation was accepted locally but central status "
            "synchronization failed"
        )
    return jsonify(
        {
            "status": "accepted",
            "message": "Manager account activated. Continue to sign in.",
            "institution_id": str(organization.id),
            "email": email,
            "mfa_setup": {
                "secret": mfa_secret,
                "otpauth_uri": (
                    "otpauth://totp/"
                    f"EduNexus:{email}?secret={mfa_secret}&issuer=EduNexus"
                ),
                "recovery_codes": recovery_codes,
            },
        }
    ), 201


@auth_bp.route("/login", methods=["POST"])
@limiter.limit("5 per minute")
def login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    totp_code = data.get("totp_code") or ""
    recovery_code = data.get("recovery_code") or ""
    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    if _use_postgres():
        try:
            user = _find_relational_user_for_update(email)
            now = datetime.now(timezone.utc)
            if user and user.locked_until:
                locked_until = user.locked_until
                if locked_until.tzinfo is None:
                    locked_until = locked_until.replace(tzinfo=timezone.utc)
                if locked_until > now:
                    return jsonify({"error": "Account temporarily locked"}), 423
            try:
                valid_password = bool(
                    user
                    and user.is_active
                    and bcrypt.check_password_hash(user.password_hash, password)
                )
            except ValueError:
                valid_password = False
            if not valid_password:
                if user and user.is_active:
                    user.failed_login_count += 1
                    if user.failed_login_count >= 5:
                        user.locked_until = now + timedelta(minutes=15)
                        user.failed_login_count = 0
                    db.session.commit()
                if user and not user.is_active:
                    return jsonify({"error": "Account disabled. Contact administrator."}), 403
                return jsonify({"error": "Invalid credentials"}), 401
            requires_mfa = user.role == "Manager" or user.mfa_enabled
            pending_mfa = bool(user.pending_mfa_secret_encrypted)
            if requires_mfa or pending_mfa:
                encrypted_secret = (
                    user.mfa_secret_encrypted
                    if user.mfa_enabled
                    else user.pending_mfa_secret_encrypted
                )
                if not encrypted_secret:
                    return jsonify(
                        {
                            "error": "MFA enrollment is required before sign-in",
                            "mfa_setup_required": True,
                        }
                    ), 403
                secret = decrypt_secret(encrypted_secret)
                valid_mfa = verify_totp(secret, str(totp_code))
                if user.mfa_enabled and not valid_mfa and recovery_code:
                    valid_mfa = consume_recovery_code(user, str(recovery_code))
                if not valid_mfa:
                    user.failed_login_count += 1
                    if user.failed_login_count >= 5:
                        user.locked_until = now + timedelta(minutes=15)
                        user.failed_login_count = 0
                    db.session.commit()
                    return jsonify(
                        {
                            "error": "Invalid credentials or MFA code",
                            "mfa_required": True,
                        }
                    ), 401
                if not user.mfa_enabled:
                    user.mfa_secret_encrypted = user.pending_mfa_secret_encrypted
                    user.pending_mfa_secret_encrypted = None
                    user.mfa_enabled = True
            user.failed_login_count = 0
            user.locked_until = None
            access_token, refresh_token = issue_relational_tokens(user)
            db.session.commit()
            return jsonify(
                {
                    "status": "ok",
                    "message": "Login successful",
                    "access_token": access_token,
                    "refresh_token": refresh_token,
                    "user": serialize_relational_user(user),
                }
            ), 200
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Relational login failed")
            return jsonify({"error": "Login failed"}), 500

    return jsonify({"error": "PostgreSQL authentication is unavailable"}), 503


@auth_bp.post("/mfa/setup")
@limiter.limit("3 per hour")
def setup_mfa():
    if not _use_postgres():
        return jsonify({"error": "MFA setup requires PostgreSQL"}), 503
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    password = data.get("password")
    if not email or not isinstance(password, str) or not password:
        return jsonify({"error": "Email and password are required"}), 400
    user = _find_relational_user_for_update(email)
    if not user or not user.is_active:
        return jsonify({"error": "Invalid credentials"}), 401
    try:
        if not bcrypt.check_password_hash(user.password_hash, password):
            db.session.rollback()
            return jsonify({"error": "Invalid credentials"}), 401
        if user.mfa_enabled:
            current_secret = decrypt_secret(user.mfa_secret_encrypted)
            valid_current = verify_totp(current_secret, str(data.get("totp_code") or ""))
            if not valid_current and data.get("recovery_code"):
                valid_current = consume_recovery_code(user, str(data["recovery_code"]))
            if not valid_current:
                db.session.rollback()
                return jsonify({"error": "Current MFA code is required"}), 401
        secret = generate_secret()
        codes, hashes = new_recovery_codes()
        user.pending_mfa_secret_encrypted = encrypt_secret(secret)
        user.recovery_code_hashes = hashes
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Institutional MFA setup failed")
        return jsonify({"error": "MFA setup is unavailable"}), 503
    return jsonify(
        {
            "secret": secret,
            "otpauth_uri": f"otpauth://totp/EduNexus:{email}?secret={secret}&issuer=EduNexus",
            "recovery_codes": codes,
        }
    ), 200


@auth_bp.post("/mfa/confirm")
@limiter.limit("5 per hour")
def confirm_mfa():
    if not _use_postgres():
        return jsonify({"error": "MFA setup requires PostgreSQL"}), 503
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    password = data.get("password")
    code = str(data.get("totp_code") or "")
    if not email or not isinstance(password, str) or not password or not code:
        return jsonify({"error": "Email, password, and authenticator code are required"}), 400
    user = find_relational_user(email=email)
    if not user or not user.is_active or not user.pending_mfa_secret_encrypted:
        return jsonify({"error": "No MFA enrollment is pending"}), 409
    try:
        if not bcrypt.check_password_hash(user.password_hash, password):
            return jsonify({"error": "Invalid credentials"}), 401
        secret = decrypt_secret(user.pending_mfa_secret_encrypted)
        if not verify_totp(secret, code):
            return jsonify({"error": "Invalid authenticator code"}), 401
        user.mfa_secret_encrypted = user.pending_mfa_secret_encrypted
        user.pending_mfa_secret_encrypted = None
        user.mfa_enabled = True
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Institutional MFA confirmation failed")
        return jsonify({"error": "MFA confirmation is unavailable"}), 503
    return jsonify({"status": "mfa_enabled"}), 200


@auth_bp.route("/refresh", methods=["POST"])
@jwt_required(refresh=True)
def refresh():
    if _use_postgres():
        try:
            tokens = rotate_refresh_token(get_jwt()["jti"])
            if not tokens:
                db.session.rollback()
                return jsonify({"error": "Refresh token invalid or revoked"}), 401
            db.session.commit()
            return jsonify(
                {
                    "status": "ok",
                    "access_token": tokens[0],
                    "refresh_token": tokens[1],
                }
            ), 200
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Relational token refresh failed")
            return jsonify({"error": "Token refresh failed"}), 500

    return jsonify({"error": "PostgreSQL token refresh is unavailable"}), 503


@auth_bp.route("/me", methods=["GET"])
@auth_bp.route("/profile", methods=["GET"])
@jwt_required_custom
def me():
    if _use_postgres():
        user = find_relational_user(identity=get_jwt_identity())
        if not user:
            return jsonify({"error": "User not found"}), 404
        return jsonify(serialize_relational_user(user)), 200
    return jsonify({"error": "PostgreSQL user lookup is unavailable"}), 503


@auth_bp.route("/change-password", methods=["POST"])
@jwt_required_custom
def change_password():
    if _use_postgres():
        user = find_relational_user(identity=get_jwt_identity())
        if not user:
            return jsonify({"error": "User not found"}), 404
        data = request.get_json(silent=True) or {}
        current_password = data.get("current_password") or ""
        new_password = data.get("new_password") or ""
        if not current_password or not new_password:
            return jsonify(
                {"error": "Current and new passwords are required"}
            ), 422
        if len(new_password) < 8:
            return jsonify(
                {"error": "New password must be at least 8 characters"}
            ), 422
        if not bcrypt.check_password_hash(user.password_hash, current_password):
            return jsonify({"error": "Current password is incorrect"}), 403
        try:
            password_hash = bcrypt.generate_password_hash(new_password)
            user.password_hash = (
                password_hash.decode("utf-8")
                if isinstance(password_hash, bytes)
                else password_hash
            )
            revoke_relational_user_sessions(user.id)
            db.session.commit()
            return jsonify(
                {
                    "status": "ok",
                    "message": "Password changed. Sign in again.",
                }
            ), 200
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Relational password change failed")
            return jsonify({"error": "Password change failed"}), 500

    return jsonify({"error": "PostgreSQL password update is unavailable"}), 503


@auth_bp.route("/logout", methods=["POST"])
@jwt_required(optional=True)
def logout():
    identity = get_jwt_identity()
    if identity and not _use_postgres():
        return jsonify({"error": "PostgreSQL session revocation is unavailable"}), 503
    if identity:
        try:
            claims = get_jwt()
            revoke_relational_session(claims.get("jti"))
            user = find_relational_user(identity=identity)
            if user:
                revoke_relational_user_sessions(user.id)
            db.session.commit()
            return jsonify({"status": "ok", "message": "Logged out"}), 200
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Relational logout failed")
            return jsonify({"error": "Logout failed"}), 500
    return jsonify({"status": "ok", "message": "Logged out"}), 200
