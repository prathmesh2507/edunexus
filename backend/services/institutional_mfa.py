"""MFA primitives for institution-local user authentication."""

import base64
import hashlib
import hmac
import secrets
import struct
import time

from cryptography.fernet import Fernet
from flask import current_app


def encrypt_secret(secret):
    key = current_app.config.get("INSTITUTION_MFA_ENCRYPTION_KEY")
    if not key:
        raise RuntimeError("INSTITUTION_MFA_ENCRYPTION_KEY is required for MFA")
    return Fernet(key.encode("ascii")).encrypt(secret.encode("ascii")).decode("ascii")


def decrypt_secret(encrypted):
    key = current_app.config.get("INSTITUTION_MFA_ENCRYPTION_KEY")
    if not key:
        raise RuntimeError("INSTITUTION_MFA_ENCRYPTION_KEY is required for MFA")
    return Fernet(key.encode("ascii")).decrypt(encrypted.encode("ascii")).decode("ascii")


def generate_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def totp(secret, at_time=None):
    key = base64.b32decode(secret.upper() + "=" * ((8 - len(secret) % 8) % 8))
    counter = int((at_time if at_time is not None else time.time()) // 30)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 15
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{value % 1000000:06d}"


def verify_totp(secret, candidate):
    if not isinstance(candidate, str) or len(candidate) != 6 or not candidate.isdigit():
        return False
    return any(
        hmac.compare_digest(totp(secret, time.time() + offset), candidate)
        for offset in (-30, 0, 30)
    )


def new_recovery_codes():
    codes = [secrets.token_urlsafe(10) for _ in range(10)]
    hashes = [hashlib.sha256(code.encode("utf-8")).hexdigest() for code in codes]
    return codes, hashes


def consume_recovery_code(user, submitted):
    if not isinstance(submitted, str) or not submitted:
        return False
    digest = hashlib.sha256(submitted.encode("utf-8")).hexdigest()
    hashes = list(user.recovery_code_hashes or [])
    for existing in hashes:
        if hmac.compare_digest(existing, digest):
            hashes.remove(existing)
            user.recovery_code_hashes = hashes
            return True
    return False
