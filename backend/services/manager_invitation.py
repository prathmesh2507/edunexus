"""Verification helpers for offline-first, signed first-Manager invitations."""

import base64
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


_TOKEN_PART = re.compile(r"^[A-Za-z0-9_-]+$")


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def _control_plane_opener(control_plane_url):
    parsed = urlsplit(control_plane_url)
    if (
        not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or (
            parsed.scheme != "https"
            and not (
                parsed.scheme == "http"
                and parsed.hostname.lower() in {"localhost", "127.0.0.1", "::1"}
            )
        )
    ):
        raise ValueError("Control plane URL must use HTTPS")
    return build_opener(_NoRedirectHandler())


def _decode_part(value):
    if not value or not _TOKEN_PART.fullmatch(value):
        raise ValueError("Malformed invitation token")
    padded = value + "=" * (-len(value) % 4)
    decoded = base64.urlsafe_b64decode(padded.encode("ascii"))
    if base64.urlsafe_b64encode(decoded).rstrip(b"=").decode("ascii") != value:
        raise ValueError("Malformed invitation token")
    return decoded


def verify_signed_invitation(token, public_key_path):
    if not isinstance(token, str) or len(token) > 8192:
        raise ValueError("Malformed invitation token")
    parts = token.split(".")
    if len(parts) != 2:
        raise ValueError("Malformed invitation token")
    payload_bytes = _decode_part(parts[0])
    signature = _decode_part(parts[1])
    if len(signature) != 64:
        raise ValueError("Malformed invitation signature")

    key_path = Path(public_key_path) if public_key_path else None
    if not key_path or not key_path.is_file():
        raise RuntimeError("Manager invitation public key is not configured")
    public_key = serialization.load_pem_public_key(key_path.read_bytes())
    if not isinstance(public_key, Ed25519PublicKey):
        raise RuntimeError("Manager invitation public key must use Ed25519")
    try:
        public_key.verify(signature, payload_bytes)
    except InvalidSignature as exc:
        raise ValueError("Invalid invitation signature") from exc

    try:
        payload = json.loads(payload_bytes)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Malformed invitation payload") from exc
    if not isinstance(payload, dict):
        raise ValueError("Malformed invitation payload")
    return payload


def validate_manager_invitation(payload, institution_id, now=None):
    required_text = (
        "aud",
        "invitation_id",
        "institution_id",
        "institution_name",
        "institution_slug",
        "institution_type",
        "email",
        "nonce",
    )
    if any(
        not isinstance(payload.get(key), str) or not payload[key]
        for key in required_text
    ):
        raise ValueError("Invitation is missing required claims")
    if payload["aud"] != "edunexus:first-manager":
        raise ValueError("Invitation has an invalid audience")
    if payload["institution_id"] != str(institution_id or ""):
        raise ValueError("Invitation belongs to a different institution")
    try:
        issued_at = int(payload["issued_at"])
        expires_at = int(payload["expires_at"])
    except ValueError as exc:
        raise ValueError("Invitation has invalid timestamps") from exc
    current_time = int((now or datetime.now(timezone.utc)).timestamp())
    if issued_at > current_time + 60:
        raise ValueError("Invitation issue time is in the future")
    if expires_at <= current_time:
        raise ValueError("Invitation has expired")
    if expires_at <= issued_at or expires_at - issued_at > 24 * 60 * 60:
        raise ValueError("Invitation expiry is invalid")
    if "@" not in payload["email"] or len(payload["email"]) > 320:
        raise ValueError("Invitation email is invalid")
    if len(payload["nonce"]) < 32 or len(payload["invitation_id"]) > 80:
        raise ValueError("Invitation identifier is invalid")
    return payload


def check_central_invitation_status(control_plane_url, token, timeout=2):
    """Return a central status when reachable; network failures preserve offline use."""
    if not control_plane_url:
        return None
    try:
        opener = _control_plane_opener(control_plane_url)
    except ValueError:
        return "unknown"
    url = control_plane_url.rstrip("/") + "/api/v1/invitations/status"
    request = Request(
        url,
        data=json.dumps({"token": token}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            result = json.loads(response.read(4096))
    except HTTPError as exc:
        if 300 <= exc.code < 400:
            return "unknown"
        try:
            result = json.loads(exc.read(4096))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return "unknown"
    except (URLError, TimeoutError, OSError, json.JSONDecodeError):
        return None
    status = result.get("status") if isinstance(result, dict) else None
    if status in {"active", "accepted", "revoked", "expired", "unknown"}:
        return status
    return "unknown"


def report_manager_invitation_accepted(control_plane_url, token, timeout=2):
    if not control_plane_url:
        return False
    try:
        opener = _control_plane_opener(control_plane_url)
    except ValueError:
        return False
    url = control_plane_url.rstrip("/") + "/api/v1/invitations/accepted"
    request = Request(
        url,
        data=json.dumps({"token": token}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            result = json.loads(response.read(4096))
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError):
        return False
    return isinstance(result, dict) and result.get("status") == "accepted"
