"""Verified PostgreSQL logical backup and isolated-database restore helpers."""

import os
import shutil
import subprocess
import tarfile
import tempfile
import hashlib
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from pathlib import PurePosixPath
from uuid import uuid4

from cryptography.fernet import InvalidToken
from flask import current_app
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from extensions import db
from models.relational import BackupRecord


def _backup_cipher():
    key = current_app.config.get("BACKUP_ENCRYPTION_KEY")
    if not key:
        if current_app.config.get("ENV") == "production":
            raise RuntimeError("Production backups require BACKUP_ENCRYPTION_KEY.")
        return None
    try:
        from cryptography.fernet import Fernet
        return Fernet(key.encode("ascii") if isinstance(key, str) else key)
    except Exception as exc:
        raise RuntimeError("BACKUP_ENCRYPTION_KEY must be a valid Fernet key") from exc


def _client_major(executable):
    try:
        result = subprocess.run(
            [executable, "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode:
        return None
    match = re.search(r"\b(\d+)(?:\.\d+)?", result.stdout or result.stderr)
    return int(match.group(1)) if match else None


def _tool(name, expected_major):
    configured_directory = current_app.config.get("POSTGRES_TOOLS_DIRECTORY")
    executable_name = f"{name}.exe" if os.name == "nt" else name
    candidates = [
        os.path.join(configured_directory, executable_name)
        if configured_directory
        else None
    ]
    resolved = shutil.which(executable_name)
    if resolved:
        candidates.append(resolved)
    if os.name == "nt":
        install_root = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        postgres_root = install_root / "PostgreSQL"
        if postgres_root.is_dir():
            candidates.extend(postgres_root.glob(f"*/bin/{executable_name}"))
    else:
        candidates.append(
            Path("/usr/lib/postgresql")
            / str(expected_major)
            / "bin"
            / executable_name
        )
    seen = set()
    for candidate in candidates:
        if not candidate:
            continue
        candidate = str(candidate)
        if candidate in seen or not os.path.isfile(candidate):
            continue
        seen.add(candidate)
        if _client_major(candidate) == expected_major:
            return candidate
    raise RuntimeError(
        f"A PostgreSQL {expected_major} client utility {name} was not found. "
        "Install matching PostgreSQL client tools or set POSTGRES_TOOLS_DIRECTORY."
    )


def _postgres_server_major(database_url):
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            version_num = int(connection.scalar(text("SHOW server_version_num")))
        return version_num // 10000
    except Exception as exc:
        raise RuntimeError("Unable to determine the PostgreSQL server version.") from exc
    finally:
        engine.dispose()


def _connection_options(database_url):
    url = make_url(database_url)
    options = []
    if url.host:
        options.extend(["--host", url.host])
    if url.port:
        options.extend(["--port", str(url.port)])
    if url.username:
        options.extend(["--username", url.username])
    if url.database:
        options.extend(["--dbname", url.database])
    allowed_options = {"sslmode", "sslcert", "sslkey", "sslrootcert", "connect_timeout"}
    for key, value in url.query.items():
        if key in allowed_options and isinstance(value, str):
            options.extend([f"--{key.replace('_', '-')}", value])
    environment = os.environ.copy()
    if url.password:
        environment["PGPASSWORD"] = url.password
    return options, environment


def _same_database(first, second):
    left = make_url(first)
    right = make_url(second)
    return (
        left.get_backend_name() == right.get_backend_name()
        and (left.host or "").lower() == (right.host or "").lower()
        and left.port == right.port
        and left.database == right.database
    )


def _record_failure(record, error):
    record.status = "failed"
    record.error_message = str(error)[:2000]
    db.session.commit()


def create_postgres_backup():
    if current_app.config.get("DATABASE_BACKEND") != "postgres":
        raise RuntimeError("PostgreSQL backup requires DATABASE_BACKEND=postgres.")
    database_url = current_app.config.get("SQLALCHEMY_DATABASE_URI")
    if not database_url or make_url(database_url).get_backend_name() != "postgresql":
        raise RuntimeError("PostgreSQL backup requires a PostgreSQL DATABASE_URL.")

    backup_directory = Path(
        current_app.config.get("POSTGRES_BACKUP_DIRECTORY")
        or os.path.join(current_app.instance_path, "backups")
    )
    backup_directory.mkdir(parents=True, exist_ok=True)

    record = BackupRecord(
        organization_id=None,
        backup_type="postgresql-custom",
        status="started",
    )
    db.session.add(record)
    db.session.flush()
    filename = f"edunexus-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid4().hex}.dump"
    destination = backup_directory / filename
    temporary = destination.with_suffix(".dump.partial")
    record.file_path = str(destination)
    db.session.commit()

    connection_args, environment = _connection_options(database_url)
    try:
        server_major = _postgres_server_major(database_url)
        pg_dump = _tool("pg_dump", server_major)
        pg_restore = _tool("pg_restore", server_major)
        result = subprocess.run(
            [
                pg_dump,
                "--format=custom",
                "--no-owner",
                "--no-acl",
                "--file",
                str(temporary),
                *connection_args,
            ],
            env=environment,
            capture_output=True,
            text=True,
            timeout=current_app.config.get("POSTGRES_BACKUP_TIMEOUT", 3600),
            check=False,
        )
        if result.returncode:
            raise RuntimeError(
                f"pg_dump failed (exit {result.returncode}): "
                f"{result.stderr.strip() or 'no diagnostic output'}"
            )
        if not temporary.is_file() or temporary.stat().st_size == 0:
            raise RuntimeError("pg_dump completed without producing a non-empty file.")

        validation = subprocess.run(
            [pg_restore, "--list", str(temporary)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            timeout=60,
            check=False,
        )
        if validation.returncode:
            raise RuntimeError(
                "The generated backup failed pg_restore validation: "
                f"{validation.stderr.strip() or 'no diagnostic output'}"
            )
        cipher = _backup_cipher()
        if cipher:
            encrypted = destination.with_suffix(".dump.enc")
            encrypted.write_bytes(cipher.encrypt(temporary.read_bytes()))
            temporary.unlink()
            destination = encrypted
            record.file_path = str(destination)
            record.backup_type = "postgresql-custom-encrypted"
        else:
            temporary.replace(destination)
        record.size_bytes = destination.stat().st_size
        record.status = "completed"
        db.session.commit()
        return record
    except (OSError, subprocess.TimeoutExpired, RuntimeError) as error:
        if temporary.exists():
            temporary.unlink()
        _record_failure(record, error)
        raise


def restore_postgres_backup(backup_path, target_database_url):
    """Restore only to a separately configured database, never the active source."""
    target_url = make_url(target_database_url)
    if _same_database(current_app.config["SQLALCHEMY_DATABASE_URI"], target_database_url):
        raise ValueError("Restore target must not be the active application database.")
    if target_url.get_backend_name() != "postgresql":
        raise ValueError("Restore target must be PostgreSQL.")

    path = Path(backup_path)
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError("Backup file is missing or empty.")
    restore_path = path
    decrypted = None
    try:
        if path.suffix == ".enc":
            cipher = _backup_cipher()
            if not cipher:
                raise ValueError("Encrypted backup requires BACKUP_ENCRYPTION_KEY.")
            with tempfile.NamedTemporaryFile(
                prefix="edunexus-restore-",
                suffix=".dump",
                delete=False,
            ) as handle:
                decrypted = Path(handle.name)
                try:
                    decrypted_contents = cipher.decrypt(path.read_bytes())
                except InvalidToken as exc:
                    raise ValueError("Encrypted backup authentication failed") from exc
                handle.write(decrypted_contents)
            restore_path = decrypted

        target_major = _postgres_server_major(target_database_url)
        pg_restore = _tool("pg_restore", target_major)
        validation = subprocess.run(
            [pg_restore, "--list", str(restore_path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            timeout=60,
            check=False,
        )
        if validation.returncode:
            raise ValueError(
                "Backup file is invalid: "
                f"{validation.stderr.strip() or 'no diagnostic output'}"
            )

        connection_args, environment = _connection_options(target_database_url)
        result = subprocess.run(
            [
                pg_restore,
                "--exit-on-error",
                "--clean",
                "--if-exists",
                "--no-owner",
                "--no-acl",
                *connection_args,
                str(restore_path),
            ],
            env=environment,
            capture_output=True,
            text=True,
            timeout=current_app.config.get("POSTGRES_RESTORE_TIMEOUT", 3600),
            check=False,
        )
        if result.returncode:
            raise RuntimeError(
                f"pg_restore failed (exit {result.returncode}): "
                f"{result.stderr.strip() or 'no diagnostic output'}"
            )

        engine = create_engine(target_database_url, pool_pre_ping=True)
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        finally:
            engine.dispose()
    finally:
        if decrypted:
            decrypted.unlink(missing_ok=True)


def create_file_backup():
    if current_app.config.get("STORAGE_PROVIDER", "local").lower() != "local":
        raise RuntimeError(
            "Uploaded-file backup currently supports only the local storage provider."
        )
    upload_root = Path(current_app.config.get("UPLOAD_FOLDER"))
    backup_directory = Path(
        current_app.config.get("POSTGRES_BACKUP_DIRECTORY")
        or os.path.join(current_app.instance_path, "backups")
    )
    backup_directory.mkdir(parents=True, exist_ok=True)
    record = BackupRecord(
        organization_id=None,
        backup_type="uploaded-files",
        status="started",
    )
    db.session.add(record)
    db.session.flush()

    filename = f"edunexus-files-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid4().hex}.tar"
    destination = backup_directory / filename
    temporary = destination.with_suffix(".tar.partial")
    record.file_path = str(destination)
    db.session.commit()
    try:
        with tarfile.open(temporary, "w") as archive:
            if upload_root.exists():
                archive.add(upload_root, arcname="uploads")
        cipher = _backup_cipher()
        if cipher:
            encrypted = destination.with_suffix(".tar.enc")
            encrypted.write_bytes(cipher.encrypt(temporary.read_bytes()))
            temporary.unlink()
            destination = encrypted
            record.file_path = str(destination)
            record.backup_type = "uploaded-files-encrypted"
        else:
            temporary.replace(destination)
        digest = hashlib.sha256(destination.read_bytes()).hexdigest()
        record.size_bytes = destination.stat().st_size
        record.error_message = f"sha256={digest}"
        record.status = "completed"
        db.session.commit()
        return record
    except Exception as error:
        temporary.unlink(missing_ok=True)
        _record_failure(record, error)
        raise


def restore_file_backup(backup_path, target_directory):
    """Restore a local file archive into a new staging directory only."""
    active_uploads = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    target = Path(target_directory).resolve()
    if target == active_uploads or active_uploads in target.parents or target in active_uploads.parents:
        raise ValueError("File restore target must be separate from active uploads.")
    if target.exists():
        raise ValueError("File restore target must not already exist.")
    if current_app.config.get("STORAGE_PROVIDER", "local").lower() != "local":
        raise ValueError("File restore currently supports only local storage.")
    target.parent.mkdir(parents=True, exist_ok=True)

    source = Path(backup_path)
    if not source.is_file() or source.stat().st_size == 0:
        raise ValueError("File backup is missing or empty.")
    archive_path = source
    decrypted_path = None
    if source.suffix == ".enc":
        cipher = _backup_cipher()
        if not cipher:
            raise ValueError("Encrypted file backup requires BACKUP_ENCRYPTION_KEY.")
        with tempfile.NamedTemporaryFile(
            prefix="edunexus-files-restore-",
            suffix=".tar",
            dir=target.parent,
            delete=False,
        ) as decrypted_file:
            decrypted_path = Path(decrypted_file.name)
            try:
                decrypted_file.write(cipher.decrypt(source.read_bytes()))
            except Exception as exc:
                decrypted_path.unlink(missing_ok=True)
                raise ValueError("Encrypted file backup authentication failed") from exc
        archive_path = decrypted_path
    elif current_app.config.get("ENV") == "production":
        raise ValueError("Production file restores require an encrypted archive.")

    staging = target.with_name(f"{target.name}.restore-{uuid4().hex}")
    try:
        with tarfile.open(archive_path, "r:") as archive:
            members = archive.getmembers()
            if not members:
                raise ValueError("File backup archive is empty.")
            for member in members:
                relative = PurePosixPath(member.name)
                if (
                    relative.is_absolute()
                    or "\\" in member.name
                    or ":" in member.name
                    or not relative.parts
                    or relative.parts[0] != "uploads"
                    or any(part in {"", ".", ".."} for part in relative.parts)
                    or not (member.isdir() or member.isfile())
                ):
                    raise ValueError("File backup contains an unsafe archive path.")
            staging.mkdir()
            for member in members:
                relative = PurePosixPath(member.name)
                destination = staging.joinpath(*relative.parts)
                if member.isdir():
                    destination.mkdir(parents=True, exist_ok=True)
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True)
                extracted = archive.extractfile(member)
                if extracted is None:
                    raise ValueError("File backup contains an unreadable file.")
                with extracted, destination.open("wb") as output:
                    shutil.copyfileobj(extracted, output)
        staging.rename(target)
        return target / "uploads"
    except tarfile.TarError as exc:
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError("File backup archive is invalid.") from exc
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    finally:
        if decrypted_path and decrypted_path.exists():
            decrypted_path.unlink()


def apply_backup_retention():
    retention_days = int(current_app.config.get("BACKUP_RETENTION_DAYS", 30))
    cutoff = datetime.now(timezone.utc).timestamp() - retention_days * 86400
    directory = Path(
        current_app.config.get("POSTGRES_BACKUP_DIRECTORY")
        or os.path.join(current_app.instance_path, "backups")
    )
    removed = []
    if directory.exists():
        for path in directory.iterdir():
            if path.is_file() and path.stat().st_mtime < cutoff:
                path.unlink()
                removed.append(str(path))
    db.session.query(BackupRecord).filter(
        BackupRecord.created_at < datetime.now(timezone.utc) - timedelta(days=retention_days)
    ).delete(synchronize_session=False)
    db.session.commit()
    return removed
