import os
from datetime import timedelta
from sqlalchemy.engine import make_url


def _super_admin_database_url():
    url = os.environ.get("SUPER_ADMIN_DATABASE_URL")
    if not url:
        return None
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    if os.environ.get("FLASK_ENV", "development").lower() == "testing":
        return url
    try:
        parsed = make_url(url)
        if (
            parsed.get_backend_name() == "postgresql"
            and parsed.host
            and parsed.host not in {"localhost", "127.0.0.1", "::1"}
            and "sslmode" not in parsed.query
        ):
            url = parsed.set(
                query={**dict(parsed.query), "sslmode": "require"}
            ).render_as_string(hide_password=False)
    except Exception:
        return url
    return url


def _database_engine_options():
    options = {
        "pool_pre_ping": True,
        "pool_recycle": int(os.environ.get("SUPER_ADMIN_DB_POOL_RECYCLE", "1800")),
    }
    if not os.environ.get("SUPER_ADMIN_DATABASE_URL", "").startswith("sqlite"):
        options.update({
            "pool_size": int(os.environ.get("SUPER_ADMIN_DB_POOL_SIZE", "10")),
            "max_overflow": int(os.environ.get("SUPER_ADMIN_DB_MAX_OVERFLOW", "20")),
        })
    return options


class Config:
    FLASK_ENV = os.environ.get("FLASK_ENV", "development").lower()
    TESTING = FLASK_ENV == "testing"
    SECRET_KEY = os.environ.get("SUPER_ADMIN_SECRET_KEY")
    JWT_SECRET_KEY = os.environ.get("SUPER_ADMIN_JWT_SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = _super_admin_database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = _database_engine_options()
    JWT_TOKEN_LOCATION = ["headers"]
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=15)
    REDIS_URL = os.environ.get("REDIS_URL", "memory://")
    RATELIMIT_STORAGE_URI = os.environ.get("REDIS_URL", "memory://")
    RATELIMIT_DEFAULT = "100 per hour"
    RATELIMIT_HEADERS_ENABLED = True
    TRUSTED_HOSTS = [
        host.strip()
        for host in os.environ.get("TRUSTED_HOSTS", "").split(",")
        if host.strip()
    ] or None
    PREFERRED_URL_SCHEME = "https"
    PLATFORM_MFA_ENCRYPTION_KEY = os.environ.get("PLATFORM_MFA_ENCRYPTION_KEY")
    LICENSE_SIGNING_PRIVATE_KEY_FILE = os.environ.get("LICENSE_SIGNING_PRIVATE_KEY_FILE")
    LICENSE_SIGNING_PUBLIC_KEY_FILE = os.environ.get("LICENSE_SIGNING_PUBLIC_KEY_FILE")
    RELEASE_SIGNING_PRIVATE_KEY_FILE = os.environ.get("RELEASE_SIGNING_PRIVATE_KEY_FILE")
    RELEASE_SIGNING_PUBLIC_KEY_FILE = os.environ.get("RELEASE_SIGNING_PUBLIC_KEY_FILE")
    MANAGER_INVITATION_SIGNING_PRIVATE_KEY_FILE = os.environ.get(
        "MANAGER_INVITATION_SIGNING_PRIVATE_KEY_FILE"
    )
    MANAGER_INVITATION_SIGNING_PUBLIC_KEY_FILE = os.environ.get(
        "MANAGER_INVITATION_SIGNING_PUBLIC_KEY_FILE"
    )
    CONTROL_PLANE_PUBLIC_URL = os.environ.get("CONTROL_PLANE_PUBLIC_URL")
    MAIL_SERVER = os.environ.get("MAIL_SERVER")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", "587"))
    MAIL_USE_TLS = os.environ.get("MAIL_USE_TLS", "true").lower() == "true"
    MAIL_USE_SSL = os.environ.get("MAIL_USE_SSL", "false").lower() == "true"
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD")
    MAIL_DEFAULT_SENDER = os.environ.get("MAIL_DEFAULT_SENDER")
    ARTIFACT_DIRECTORY = os.environ.get("ARTIFACT_DIRECTORY", "/data/artifacts")
    PLATFORM_BACKUP_DIRECTORY = os.environ.get("PLATFORM_BACKUP_DIRECTORY", "/data/backups")
    PLATFORM_BACKUP_ENCRYPTION_KEY = os.environ.get("PLATFORM_BACKUP_ENCRYPTION_KEY")
    TELEMETRY_ENABLED = os.environ.get("TELEMETRY_ENABLED", "false").lower() == "true"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "true").lower() == "true"
    MAX_CONTENT_LENGTH = 100 * 1024 * 1024
    JSON_SORT_KEYS = False
