import hashlib
import mimetypes
import os
from pathlib import Path, PurePosixPath
from uuid import uuid4


class StorageProvider:
    def save(self, data, *, institution_id, category, filename): raise NotImplementedError
    def read(self, storage_key): raise NotImplementedError
    def delete(self, storage_key): raise NotImplementedError
    def exists(self, storage_key): raise NotImplementedError
    def get_download_url(self, storage_key): raise NotImplementedError
    def get_metadata(self, storage_key): raise NotImplementedError


def safe_storage_key(institution_id, category, filename):
    cleaned = Path(filename or "upload").name
    cleaned = "".join(ch for ch in cleaned if ch.isascii() and (ch.isalnum() or ch in "._- "))
    cleaned = cleaned.strip().replace(" ", "_") or "upload"
    suffix = Path(cleaned).suffix
    stem = Path(cleaned).stem[:80]
    institution = "".join(ch for ch in str(institution_id or "shared") if ch.isalnum() or ch in "-_") or "shared"
    category = "".join(ch for ch in str(category or "documents") if ch.isalnum() or ch in "-_") or "documents"
    return str(PurePosixPath(institution, category, f"{uuid4().hex}-{stem}{suffix.lower()}"))


class LocalStorageProvider(StorageProvider):
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, storage_key):
        relative = PurePosixPath(storage_key)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Invalid storage key")
        path = (self.root / Path(*relative.parts)).resolve()
        if path != self.root and self.root not in path.parents:
            raise ValueError("Storage key escapes the storage root")
        return path

    def save(self, data, *, institution_id, category, filename):
        key = safe_storage_key(institution_id, category, filename)
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return key

    def read(self, storage_key):
        path = self._path(storage_key)
        if not path.is_file():
            raise FileNotFoundError(storage_key)
        return path.read_bytes()

    def delete(self, storage_key):
        path = self._path(storage_key)
        if path.is_file():
            path.unlink()

    def exists(self, storage_key):
        return self._path(storage_key).is_file()

    def get_download_url(self, storage_key):
        return None

    def get_metadata(self, storage_key):
        path = self._path(storage_key)
        data = path.read_bytes()
        return {
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "mime_type": mimetypes.guess_type(path.name)[0],
        }


class S3CompatibleStorageProvider(StorageProvider):
    def __init__(self, bucket, endpoint_url=None, access_key=None, secret_key=None, region="auto"):
        try:
            import boto3
        except ImportError as exc:
            raise RuntimeError("S3 storage requires boto3") from exc
        self.bucket = bucket
        if not self.bucket:
            raise RuntimeError("S3_BUCKET is required for S3-compatible storage")
        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region,
        )

    def save(self, data, *, institution_id, category, filename):
        key = safe_storage_key(institution_id, category, filename)
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data)
        return key

    def read(self, storage_key):
        return self.client.get_object(Bucket=self.bucket, Key=storage_key)["Body"].read()

    def delete(self, storage_key):
        self.client.delete_object(Bucket=self.bucket, Key=storage_key)

    def exists(self, storage_key):
        try:
            self.client.head_object(Bucket=self.bucket, Key=storage_key)
            return True
        except Exception:
            return False

    def get_download_url(self, storage_key):
        return self.client.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": storage_key}, ExpiresIn=300
        )

    def get_metadata(self, storage_key):
        result = self.client.head_object(Bucket=self.bucket, Key=storage_key)
        return {"size": result["ContentLength"], "mime_type": result.get("ContentType")}


def get_storage_provider(app):
    provider = app.config.get("_STORAGE_PROVIDER")
    if provider:
        return provider
    if app.config.get("STORAGE_PROVIDER") == "s3":
        provider = S3CompatibleStorageProvider(
            app.config.get("S3_BUCKET"),
            app.config.get("S3_ENDPOINT_URL"),
            app.config.get("S3_ACCESS_KEY"),
            app.config.get("S3_SECRET_KEY"),
            app.config.get("S3_REGION"),
        )
    else:
        provider = LocalStorageProvider(app.config.get("UPLOAD_FOLDER"))
    app.config["_STORAGE_PROVIDER"] = provider
    return provider
