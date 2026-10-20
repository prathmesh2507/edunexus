"""Single-use email actions for activation, verification, and password reset."""

import hashlib
import re
import secrets
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from urllib.parse import quote, urlsplit

from flask import current_app
from sqlalchemy import select, update

from extensions import db
from models.relational import PasswordResetToken, User


_PURPOSES = {"activation", "email_verification", "password_reset"}
_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{40,128}$")


def _token_digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def issue_account_token(user, purpose, lifetime):
    if purpose not in _PURPOSES:
        raise ValueError("Unsupported account action.")
    db.session.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.purpose == purpose,
            PasswordResetToken.used.is_(False),
        )
        .values(used=True)
    )
    token = secrets.token_urlsafe(32)
    db.session.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=_token_digest(token),
            purpose=purpose,
            used=False,
            expires_at=datetime.now(timezone.utc) + lifetime,
        )
    )
    return token


def issue_activation_token(user):
    lifetime = current_app.config["ACCOUNT_ACTION_TTL_SECONDS"]["activation"]
    return issue_account_token(
        user,
        "activation",
        timedelta(seconds=lifetime),
    )


def deliver_account_activation(user, token):
    try:
        send_account_action_email(user, token, "activation")
    except Exception:
        current_app.logger.exception(
            "Account activation email delivery failed",
            extra={"user_id": str(user.id)},
        )
        return False
    return True


def consume_account_token(token, purpose):
    if (
        purpose not in _PURPOSES
        or not isinstance(token, str)
        or not _TOKEN_PATTERN.fullmatch(token)
    ):
        return None, None
    record = db.session.scalars(
        select(PasswordResetToken)
        .where(
            PasswordResetToken.token_hash == _token_digest(token),
            PasswordResetToken.purpose == purpose,
            PasswordResetToken.used.is_(False),
        )
        .with_for_update()
    ).first()
    if not record:
        return None, None
    expires_at = record.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= datetime.now(timezone.utc):
        record.used = True
        return None, record
    user = db.session.get(User, record.user_id)
    if not user:
        record.used = True
        return None, record
    record.used = True
    return user, record


def send_account_action_email(user, token, purpose):
    server = current_app.config.get("MAIL_SERVER")
    sender = current_app.config.get("MAIL_DEFAULT_SENDER")
    if not server or not sender:
        raise RuntimeError("Account email delivery is not configured.")
    if purpose not in _PURPOSES:
        raise ValueError("Unsupported account action.")

    app_url = current_app.config.get("APP_URL", "").rstrip("/")
    parsed_url = urlsplit(app_url)
    if not parsed_url.hostname or parsed_url.scheme not in {"https", "http"}:
        raise RuntimeError("A valid application URL is required for account email.")
    if parsed_url.scheme != "https" and parsed_url.hostname not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        raise RuntimeError("Account action links require HTTPS.")

    labels = {
        "activation": ("Activate your EduNexus account", "Set a password and activate"),
        "email_verification": ("Verify your EduNexus email", "Verify your email address"),
        "password_reset": ("Reset your EduNexus password", "Set a new password"),
    }
    subject, action = labels[purpose]
    link = (
        f"{app_url}/account-access.html#purpose={purpose}"
        f"&token={quote(token, safe='')}"
    )
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = user.email
    message.set_content(
        f"Hello {user.full_name},\n\n{action} using this single-use link:\n"
        f"{link}\n\nThe link expires in "
        f"{int(current_app.config['ACCOUNT_ACTION_TTL_SECONDS'][purpose] / 3600)} hours. "
        "If you did not request this, you can ignore this message."
    )

    username = current_app.config.get("MAIL_USERNAME")
    password = current_app.config.get("MAIL_PASSWORD")
    if bool(username) != bool(password):
        raise RuntimeError("SMTP username and password must be configured together.")
    use_ssl = current_app.config.get("MAIL_USE_SSL", False)
    use_tls = current_app.config.get("MAIL_USE_TLS", True)
    if use_ssl and use_tls:
        raise RuntimeError("Configure SMTP with either implicit SSL or STARTTLS, not both.")

    connection = None
    try:
        context = ssl.create_default_context()
        if use_ssl:
            connection = smtplib.SMTP_SSL(
                server,
                current_app.config.get("MAIL_PORT", 587),
                context=context,
                timeout=15,
            )
        else:
            connection = smtplib.SMTP(
                server,
                current_app.config.get("MAIL_PORT", 587),
                timeout=15,
            )
            connection.ehlo()
            if use_tls:
                connection.starttls(context=context)
                connection.ehlo()
        if username:
            connection.login(username, password)
        refused = connection.send_message(message)
        if refused:
            raise RuntimeError("SMTP server refused account email delivery.")
    except (OSError, smtplib.SMTPException) as exc:
        raise RuntimeError("Account email delivery failed.") from exc
    finally:
        if connection is not None:
            try:
                connection.quit()
            except (OSError, smtplib.SMTPException):
                current_app.logger.warning("SMTP connection did not close cleanly.")
