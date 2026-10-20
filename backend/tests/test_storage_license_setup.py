import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from services.licensing import verify_license_file
from services.storage import LocalStorageProvider


class StorageLicenseTests(unittest.TestCase):
    def test_local_storage_round_trip_and_traversal_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            provider = LocalStorageProvider(directory)
            key = provider.save(
                b"test-file",
                institution_id="institution-a",
                category="documents",
                filename="report.txt",
            )
            self.assertTrue(provider.exists(key))
            self.assertEqual(provider.read(key), b"test-file")
            with self.assertRaises(ValueError):
                provider.read("../outside.txt")
            provider.delete(key)
            self.assertFalse(provider.exists(key))

    def test_license_signature_rejects_modification_and_accepts_valid_license(self):
        private_key = Ed25519PrivateKey.generate()
        public_key = private_key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        payload = {
            "institution_id": "institution-a",
            "institution_name": "Test College",
            "plan": "standard",
            "expires_at": "2099-12-31",
            "student_limit": 500,
            "enabled_modules": ["core"],
            "license_version": 1,
        }
        import base64, json
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        document = {
            "payload": payload,
            "signature": base64.b64encode(private_key.sign(canonical)).decode("ascii"),
        }
        with tempfile.TemporaryDirectory() as directory:
            license_path = Path(directory) / "license.json"
            license_path.write_text(json.dumps(document), encoding="utf-8")
            result = verify_license_file(
                license_path,
                public_key.decode("utf-8"),
                institution_id="institution-a",
            )
            self.assertTrue(result["valid"])

            document["payload"]["institution_id"] = "institution-b"
            license_path.write_text(json.dumps(document), encoding="utf-8")
            modified = verify_license_file(
                license_path,
                public_key.decode("utf-8"),
                institution_id="institution-a",
            )
            self.assertFalse(modified["valid"])

    def test_license_expiry_mismatch_and_invalid_signature_are_rejected(self):
        private_key = Ed25519PrivateKey.generate()
        public_key = private_key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        payload = {
            "institution_id": "institution-a",
            "institution_name": "Test College",
            "plan": "standard",
            "expires_at": (date.today() - timedelta(days=30)).isoformat(),
            "student_limit": 500,
            "enabled_modules": ["core"],
            "license_version": 1,
            "grace_days": 0,
        }
        import base64, json
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        document = {
            "payload": payload,
            "signature": base64.b64encode(private_key.sign(canonical)).decode("ascii"),
        }
        with tempfile.TemporaryDirectory() as directory:
            license_path = Path(directory) / "license.json"
            license_path.write_text(json.dumps(document), encoding="utf-8")
            expired = verify_license_file(
                license_path,
                public_key.decode("utf-8"),
                institution_id="institution-a",
            )
            self.assertFalse(expired["valid"])
            self.assertEqual(expired["status"], "expired")

            mismatched = verify_license_file(
                license_path,
                public_key.decode("utf-8"),
                institution_id="institution-b",
            )
            self.assertFalse(mismatched["valid"])

            document["payload"]["institution_name"] = "Modified Name"
            license_path.write_text(json.dumps(document), encoding="utf-8")
            invalid_signature = verify_license_file(
                license_path,
                public_key.decode("utf-8"),
                institution_id="institution-a",
            )
            self.assertFalse(invalid_signature["valid"])

