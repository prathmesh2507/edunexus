#!/usr/bin/env python3
"""Offline Ed25519 license issuer. Run only on the platform owner's secure machine."""
import argparse
import base64
import json
from datetime import date
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-key", required=True)
    parser.add_argument("--institution-id", required=True)
    parser.add_argument("--institution-name", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--expires-at", required=True)
    parser.add_argument("--student-limit", type=int, default=500)
    parser.add_argument("--modules", default="core")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    try:
        date.fromisoformat(args.expires_at)
    except ValueError as exc:
        raise SystemExit("expires-at must use YYYY-MM-DD") from exc

    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    except ImportError as exc:
        raise SystemExit("Install cryptography before issuing licenses") from exc

    key_path = Path(args.private_key)
    key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise SystemExit("Private key must be Ed25519")

    payload = {
        "license_id": f"LIC-{date.today():%Y%m%d}-{key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()[:12]}",
        "institution_id": args.institution_id,
        "institution_name": args.institution_name,
        "plan": args.plan,
        "issue_date": date.today().isoformat(),
        "expires_at": args.expires_at,
        "student_limit": args.student_limit,
        "enabled_modules": [item.strip() for item in args.modules.split(",") if item.strip()],
        "license_status": "active",
        "license_version": 1,
        "grace_days": 7,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    signature = key.sign(canonical)
    document = {"payload": payload, "signature": base64.b64encode(signature).decode("ascii")}
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(document, indent=2), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
