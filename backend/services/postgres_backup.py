"""Verified PostgreSQL logical backup and isolated-database restore helpers."""

import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from flask import current_app
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from extensions import db
from models.relational import BackupRecord


def _tool(name):
    configured_directory = current_app.config.get("POSTGRES_TOOLS_DIRECTORY")
    executable_name = f"{name}.exe" if os.name == "nt" else name
    executable = (
        os.path.join(configured_directory, executable_name)
        if configured_directory
        else None
    )
    if executable and os.path.isfile(executable):
        return executable
    resolved = shutil.which(executable_name)
    if resolved:
        return resolved
    if os.name == "nt":
        install_root = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        postgres_root = install_root / "PostgreSQL"
        if postgres_root.is_dir():
            candidates = sorted(
                postgres_root.glob(f"*/bin/{executable_name}"),
                key=lambda path: tuple(
                    int(part) for part in path.parent.parent.name.split(".")
                ),
                reverse=True,
            )
            for candidate in candidates:
                if candidate.is_file():
                    return str(candidate)
    raise RuntimeError(
        f"{name} was not found. Install PostgreSQL client tools and add them to PATH "
        "or set POSTGRES_TOOLS_DIRECTORY."
    )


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
        pg_dump = _tool("pg_dump")
        pg_restore = _tool("pg_restore")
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
    pg_restore = _tool("pg_restore")
    validation = subprocess.run(
        [pg_restore, "--list", str(path)],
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
            str(path),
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
