# config.py - Production-ready configuration with security best practices

from datetime import timedelta
import os
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))
<<<<<<< HEAD


def _database_url():
    url = os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if url and url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url and url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url
=======
>>>>>>> d37af55a6e65b90a7120bd3bd0d783082491f8f2


class Config:
    """Base configuration with development defaults"""
<<<<<<< HEAD

    # Security: These MUST be set via environment variables in production
    SECRET_KEY = os.environ.get("SECRET_KEY", "edunexus-development-secret-change-before-deploy")
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "edunexus-development-jwt-change-before-deploy")
    MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/edunexus")

    # Optional while existing application routes are still MongoDB-backed.
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_recycle": 3600, "pool_pre_ping": True}
=======

    # Security: These MUST be set via environment variables in production
    SECRET_KEY = os.environ.get("SECRET_KEY", "edunexus-development-secret-change-before-deploy")
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "edunexus-development-jwt-change-before-deploy")
    MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/edunexus")
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
>>>>>>> d37af55a6e65b90a7120bd3bd0d783082491f8f2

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
    UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), 'uploads')
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 MB max file size (security limit)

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
    RATELIMIT_STORAGE_URL = os.environ.get("REDIS_URL", "memory://")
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
    AUTO_BACKUP_ENABLED = os.environ.get("AUTO_BACKUP_ENABLED", "false").lower() == "true"


class DevelopmentConfig(Config):
    """Development-specific configuration"""
    DEBUG = True
    TESTING = False

    # More lenient defaults for development (still require env vars)
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-production")
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "dev-jwt-secret-change-in-production")
<<<<<<< HEAD
    SQLALCHEMY_DATABASE_URI = _database_url()
=======
    MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/edunexus")
>>>>>>> d37af55a6e65b90a7120bd3bd0d783082491f8f2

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
<<<<<<< HEAD
    SQLALCHEMY_DATABASE_URI = _database_url()
=======
    MONGO_URI = os.environ.get("TEST_MONGO_URI", "mongodb://localhost:27017/edunexus_test")
>>>>>>> d37af55a6e65b90a7120bd3bd0d783082491f8f2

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
    if env == "production":
        required = ("SECRET_KEY", "JWT_SECRET_KEY", "MONGO_URI")
        missing = [key for key in required if not os.environ.get(key)]
        if missing:
            raise RuntimeError(
                "Production configuration is missing required environment variables: "
                + ", ".join(missing)
            )
    return selected
