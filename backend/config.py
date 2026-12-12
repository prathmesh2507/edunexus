# config.py - Production-ready configuration with security best practices

from datetime import timedelta
import os
from urllib.parse import urlparse
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _database_url():
    if os.environ.get("FLASK_ENV", "development").lower() == "testing":
        url = os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL")
    else:
        url = os.environ.get("DATABASE_URL")
    if url and url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url and url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    if not url:
        return url
    try:
        from sqlalchemy.engine import make_url

        parsed = make_url(url)
        if (
            os.environ.get("FLASK_ENV", "development").lower() != "testing"
            and parsed.get_backend_name() == "postgresql"
            and parsed.host
            and parsed.host not in {"localhost", "127.0.0.1", "::1"}
            and "sslmode" not in parsed.query
        ):
            url = parsed.set(query={**dict(parsed.query), "sslmode": "require"}).render_as_string(hide_password=False)
    except Exception:
        return url
    return url


def _database_engine_options(database_url):
    base = {"pool_recycle": int(os.environ.get("DB_POOL_RECYCLE", "1800")), "pool_pre_ping": True}
    if database_url and not str(database_url).startswith("sqlite"):
        base.update({
            "pool_size": int(os.environ.get("DB_POOL_SIZE", "10")),
            "max_overflow": int(os.environ.get("DB_MAX_OVERFLOW", "20")),
        })
    return base


class Config:
    """Base configuration with development defaults"""

    # Security: These MUST be set via environment variables in production
    SECRET_KEY = os.environ.get("SECRET_KEY", "edunexus-development-secret-change-before-deploy")
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "edunexus-development-jwt-change-before-deploy")
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = _database_engine_options(SQLALCHEMY_DATABASE_URI)
    DATABASE_BACKEND = "postgres"
    POSTGRES_BACKUP_DIRECTORY = os.environ.get("POSTGRES_BACKUP_DIRECTORY")
    POSTGRES_TOOLS_DIRECTORY = os.environ.get("POSTGRES_TOOLS_DIRECTORY")
    DATABASE_RESTORE_URL = os.environ.get("DATABASE_RESTORE_URL")
    FILE_RESTORE_DIRECTORY = os.environ.get("FILE_RESTORE_DIRECTORY")
    POSTGRES_BACKUP_TIMEOUT = int(os.environ.get("POSTGRES_BACKUP_TIMEOUT", "3600"))
    POSTGRES_RESTORE_TIMEOUT = int(os.environ.get("POSTGRES_RESTORE_TIMEOUT", "3600"))
    POSTGRES_RESTORE_MAX_BYTES = int(
        os.environ.get("POSTGRES_RESTORE_MAX_BYTES", str(1024 * 1024 * 1024))
    )

    # Environment detection
    ENV = os.environ.get("FLASK_ENV", "development")
    DEBUG = ENV == "development"

    # JWT Configuration - Bearer token based (headers only)
    JWT_TOKEN_LOCATION = ["headers"]
    JWT_HEADER_NAME = "Authorization"
    JWT_HEADER_TYPE = "Bearer"

    # Token expiration times
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=20)
    JWT_REFRESH_TOKEN_EXPIRES = timedelta(days=30)

    # File Upload Configuration
    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER") or os.path.join(os.path.dirname(__file__), 'uploads')
    MAX_UPLOAD_SIZE_MB = int(os.environ.get("MAX_UPLOAD_SIZE_MB", "16"))
    MAX_CONTENT_LENGTH = MAX_UPLOAD_SIZE_MB * 1024 * 1024
    STORAGE_PROVIDER = os.environ.get("STORAGE_PROVIDER", "local").lower()
    S3_ENDPOINT_URL = os.environ.get("S3_ENDPOINT_URL") or None
    S3_BUCKET = os.environ.get("S3_BUCKET") or None
    S3_ACCESS_KEY = os.environ.get("S3_ACCESS_KEY") or None
    S3_SECRET_KEY = os.environ.get("S3_SECRET_KEY") or None
    S3_REGION = os.environ.get("S3_REGION") or "auto"

    # Allowed file extensions
    ALLOWED_EXTENSIONS = {
        'document': {'pdf', 'doc', 'docx', 'txt', 'odt', 'rtf'},
        'image': {'png', 'jpg', 'jpeg', 'gif', 'bmp', 'svg', 'webp'},
        'spreadsheet': {'xls', 'xlsx', 'csv', 'ods'},
        'presentation': {'ppt', 'pptx', 'odp'},
        'archive': {'zip', 'rar', '7z', 'tar', 'gz'},
        'video': {'mp4', 'avi', 'mov', 'wmv', 'flv', 'mkv'},
        'audio': {'mp3', 'wav', 'ogg', 'flac', 'm4a'}
    }

    # Security Headers
    SECURITY_HEADERS = {
        'X-Content-Type-Options': 'nosniff',
        'X-Frame-Options': 'DENY',
        'X-XSS-Protection': '1; mode=block',
        'Strict-Transport-Security': 'max-age=31536000; includeSubDomains',
        'Content-Security-Policy': "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'"
    }

    # Rate Limiting Configuration
    RATELIMIT_STORAGE_URI = os.environ.get(
        "RATELIMIT_STORAGE_URI",
        os.environ.get("REDIS_URL", "memory://"),
    )
    RATELIMIT_DEFAULT = "100 per hour"
    RATELIMIT_HEADERS_ENABLED = True

    # CORS Configuration
    CORS_ORIGINS = [
        origin.strip()
        for origin in os.environ.get(
            "CORS_ORIGINS",
            "http://localhost:3000,http://localhost:5000",
        ).split(",")
        if origin.strip()
    ]
    TRUSTED_HOSTS = [
        host.strip()
        for host in os.environ.get("TRUSTED_HOSTS", "").split(",")
        if host.strip()
    ] or None
    PREFERRED_URL_SCHEME = "https"
    AUTO_BACKUP_ENABLED = os.environ.get("AUTO_BACKUP_ENABLED", "false").lower() == "true"
    BACKUP_FOLDER = os.environ.get("BACKUP_FOLDER") or os.path.join(os.path.dirname(__file__), "backups")
    BACKUP_RETENTION_DAYS = int(os.environ.get("BACKUP_RETENTION_DAYS", "30"))
    BACKUP_ENCRYPTION_KEY = os.environ.get("BACKUP_ENCRYPTION_KEY") or None
    LICENSE_FILE = os.environ.get("LICENSE_FILE")
    LICENSE_PUBLIC_KEY = os.environ.get("LICENSE_PUBLIC_KEY")
    INSTITUTION_ID = os.environ.get("INSTITUTION_ID")
    INSTITUTION_NAME = os.environ.get("INSTITUTION_NAME")
    MANAGER_INVITATION_SIGNING_PUBLIC_KEY_FILE = os.environ.get(
        "MANAGER_INVITATION_SIGNING_PUBLIC_KEY_FILE"
    )
    INSTITUTION_MFA_ENCRYPTION_KEY = os.environ.get(
        "INSTITUTION_MFA_ENCRYPTION_KEY"
    )
    TELEMETRY_ENABLED = os.environ.get("TELEMETRY_ENABLED", "false").lower() == "true"
    CONTROL_PLANE_URL = os.environ.get("CONTROL_PLANE_URL")
    APP_URL = os.environ.get("APP_URL", "http://localhost:5000")
    APP_VERSION = os.environ.get("APP_VERSION", "0.1.0")
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "true").lower() == "true"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = os.environ.get("SESSION_COOKIE_SAMESITE", "Lax")
    MAIL_SERVER = os.environ.get("MAIL_SERVER")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", "587"))
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD")
    MAIL_DEFAULT_SENDER = os.environ.get("MAIL_DEFAULT_SENDER")
    MAIL_USE_TLS = os.environ.get("MAIL_USE_TLS", "true").lower() == "true"
    MAIL_USE_SSL = os.environ.get("MAIL_USE_SSL", "false").lower() == "true"
    ACCOUNT_ACTION_TTL_SECONDS = {
        "activation": 48 * 60 * 60,
        "email_verification": 24 * 60 * 60,
        "password_reset": 60 * 60,
    }


class DevelopmentConfig(Config):
    """Development-specific configuration"""
    DEBUG = True
    TESTING = False

    # More lenient defaults for development (still require env vars)
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-production")
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "dev-jwt-secret-change-in-production")
    SQLALCHEMY_DATABASE_URI = _database_url()

    # Longer expiration for development convenience
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=2)


class ProductionConfig(Config):
    """Production-specific configuration"""
    DEBUG = False
    TESTING = False

    # Stricter limits in production
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10 MB in production

    # Shorter token expiration for security
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=15)

    # More restrictive rate limiting
    RATELIMIT_DEFAULT = "50 per hour"


class TestingConfig(Config):
    """Testing-specific configuration"""
    TESTING = True
    DEBUG = True

    # Use test database
    SQLALCHEMY_DATABASE_URI = _database_url() or "sqlite:///:memory:"

    # Disable rate limiting in tests
    RATELIMIT_ENABLED = False


# Configuration dictionary
config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'testing': TestingConfig,
    'default': DevelopmentConfig
}


def get_config():
    """Get configuration based on FLASK_ENV environment variable"""
    env = os.environ.get('FLASK_ENV', 'development')
    selected = config.get(env, config['default'])
    database_backend = os.environ.get("DATABASE_BACKEND", "postgres").lower()
    if database_backend != "postgres":
        raise RuntimeError("Production deployments require PostgreSQL only.")
    if env == "production":
        required = ["SECRET_KEY", "JWT_SECRET_KEY"]
        required.append("DATABASE_URL")
        required.append("REDIS_URL")
        required.append("BACKUP_ENCRYPTION_KEY")
        required.append("APP_URL")
        required.append("TRUSTED_HOSTS")
        missing = [key for key in required if not os.environ.get(key)]
        if missing:
            raise RuntimeError(
                "Production configuration is missing required environment variables: "
                + ", ".join(missing)
            )
        if os.environ["REDIS_URL"].startswith("memory://"):
            raise RuntimeError("Production requires Redis-backed rate-limit storage.")
        if os.environ.get("STORAGE_PROVIDER", "local").lower() == "s3":
            missing_storage = [
                key
                for key in ("S3_BUCKET", "S3_ACCESS_KEY", "S3_SECRET_KEY")
                if not os.environ.get(key)
            ]
            if missing_storage:
                raise RuntimeError(
                    "S3 storage is missing required environment variables: "
                    + ", ".join(missing_storage)
                )
        if urlparse(os.environ["APP_URL"]).scheme.lower() != "https":
            raise RuntimeError("Production APP_URL must use HTTPS.")
        trusted_hosts = [
            host.strip()
            for host in os.environ["TRUSTED_HOSTS"].split(",")
            if host.strip()
        ]
        if not trusted_hosts or "*" in trusted_hosts:
            raise RuntimeError(
                "Production TRUSTED_HOSTS must explicitly list allowed host names."
            )
        if os.environ.get("SESSION_COOKIE_SECURE", "true").lower() != "true":
            raise RuntimeError("Production session cookies must be Secure.")
        try:
            from cryptography.fernet import Fernet

            Fernet(os.environ["BACKUP_ENCRYPTION_KEY"].encode("ascii"))
        except (ImportError, UnicodeEncodeError, ValueError):
            raise RuntimeError(
                "Production BACKUP_ENCRYPTION_KEY must be a valid Fernet key."
            ) from None
    return selected
