"""Relational authentication operations used while database migration proceeds."""

from datetime import datetime, timedelta, timezone
import hashlib
import uuid

from flask import current_app
from flask_jwt_extended import create_access_token, create_refresh_token, decode_token
from sqlalchemy import select, update

from extensions import bcrypt, db
from models.relational import RefreshToken, Session, User


def _token_digest(jti):
    return hashlib.sha256(jti.encode("utf-8")).hexdigest()


def find_user(identity=None, email=None):
    query = select(User)
    if email is not None:
        query = query.where(User.email == email)
    elif identity is not None:
        query = query.where(User.public_id == str(identity))
        try:
            query = select(User).where(
                (User.public_id == str(identity))
                | (User.id == uuid.UUID(str(identity)))
            )
        except ValueError:
            pass
    else:
        return None
    return db.session.scalars(query.limit(1)).first()


def serialize_user(user):
    return {
        "id": str(user.id),
        "user_id": user.public_id or str(user.id),
        "public_id": user.public_id,
        "email": user.email,
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role,
        "department_id": str(user.department_id) if user.department_id else None,
        "organization_id": (
            str(user.organization_id) if user.organization_id else None
        ),
        "is_active": user.is_active,
        "profile": user.profile or {},
    }


def issue_tokens(user):
    identity = user.public_id or str(user.id)
    claims = {
        "role": user.role,
        "user_id": str(user.id),
        "organization_id": (
            str(user.organization_id) if user.organization_id else None
        ),
        "is_platform_admin": bool(user.is_platform_admin),
    }
    access_token = create_access_token(identity=identity, additional_claims=claims)
    refresh_token = create_refresh_token(
        identity=identity,
        additional_claims=claims,
    )

    access_claims = decode_token(access_token, allow_expired=True)
    refresh_claims = decode_token(refresh_token, allow_expired=True)
    now = datetime.now(timezone.utc)
    access_expires = current_app.config["JWT_ACCESS_TOKEN_EXPIRES"]
    refresh_expires = current_app.config["JWT_REFRESH_TOKEN_EXPIRES"]
    db.session.add(
        Session(
            user_id=user.id,
            jti=access_claims["jti"],
            token_type="access",
            revoked=False,
            expires_at=now + (
                access_expires if isinstance(access_expires, timedelta) else timedelta(seconds=access_expires)
            ),
        )
    )
    db.session.add(
        RefreshToken(
            user_id=user.id,
            token_hash=_token_digest(refresh_claims["jti"]),
            revoked=False,
            expires_at=now + (
                refresh_expires if isinstance(refresh_expires, timedelta) else timedelta(seconds=refresh_expires)
            ),
        )
    )
    return access_token, refresh_token


def authenticate(email, password):
    user = find_user(email=email)
    if not user or not user.is_active:
        return None
    if not bcrypt.check_password_hash(user.password_hash, password):
        return None
    return user


def session_is_valid(jti):
    if not jti:
        return False
    return db.session.scalars(
        select(Session.id).where(
            Session.jti == jti,
            Session.revoked.is_(False),
            Session.expires_at > datetime.now(timezone.utc),
        )
    ).first() is not None


def revoke_access_session(jti):
    session = db.session.scalars(
        select(Session).where(Session.jti == jti).with_for_update()
    ).first()
    if session:
        session.revoked = True


def revoke_user_sessions(user_id):
    db.session.execute(
        update(Session)
        .where(Session.user_id == user_id, Session.revoked.is_(False))
        .values(revoked=True)
    )
    db.session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked.is_(False))
        .values(revoked=True)
    )


def rotate_refresh_token(jti):
    token_record = db.session.scalars(
        select(RefreshToken)
        .where(
            RefreshToken.token_hash == _token_digest(jti),
            RefreshToken.revoked.is_(False),
            RefreshToken.expires_at > datetime.now(timezone.utc),
        )
        .with_for_update()
    ).first()
    if not token_record:
        return None
    token_record.revoked = True
    user = db.session.get(User, token_record.user_id)
    if not user or not user.is_active:
        return None
    access_token, refresh_token = issue_tokens(user)
    return access_token, refresh_token
