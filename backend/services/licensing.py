import base64
import json
from datetime import date, datetime, timezone
from pathlib import Path


def _decode_public_key(value):
    from cryptography.hazmat.primitives import serialization
    data = value.encode("utf-8") if isinstance(value, str) else value
    if isinstance(value, str) and "\n" not in value and len(value) > 100:
        data = base64.b64decode(value)
    if isinstance(data, bytes) and data.lstrip().startswith(b"-----"):
        return serialization.load_pem_public_key(data)
    return serialization.load_ssh_public_key(data)


def verify_license_file(path, public_key_value, institution_id=None):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives import serialization

    license_path = Path(path)
    if not license_path.is_file():
        return {"status": "missing", "valid": False, "reason": "License file not found"}
    try:
        document = json.loads(license_path.read_text(encoding="utf-8"))
        payload = document["payload"]
        signature = base64.b64decode(document["signature"], validate=True)
        public_key = _decode_public_key(public_key_value)
        if not isinstance(public_key, Ed25519PublicKey):
            raise ValueError("License public key must be Ed25519")
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        public_key.verify(signature, canonical)
    except (KeyError, json.JSONDecodeError, ValueError, InvalidSignature) as exc:
        return {"status": "invalid", "valid": False, "reason": str(exc)}

    if institution_id and str(payload.get("institution_id")) != str(institution_id):
        return {"status": "invalid", "valid": False, "reason": "License belongs to another institution"}

    try:
        expiry = date.fromisoformat(str(payload["expires_at"]))
    except (KeyError, ValueError):
        return {"status": "invalid", "valid": False, "reason": "License has an invalid expiration date"}
    today = date.today()
    if expiry < today:
        grace_days = int(payload.get("grace_days", 7))
        grace_end = expiry.fromordinal(expiry.toordinal() + grace_days)
        status = "grace" if today <= grace_end else "expired"
    else:
        status = "active"
    return {"status": status, "valid": status in {"active", "grace"}, "payload": payload}
