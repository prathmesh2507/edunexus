# Flask application factory.

from flask import Flask, abort, request
from flask_cors import CORS
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import ArgumentError, SQLAlchemyError
from sqlalchemy.engine import make_url
from config import get_config
from extensions import db, migrate, bcrypt, jwt, limiter
from utils.backup_scheduler import schedule_backup


def normalize_host_header(host_header):
    if not isinstance(host_header, str):
        return ""
    host = host_header.strip().lower()
    if host.startswith("["):
        closing = host.find("]")
        if closing != -1:
            return host[1:closing]
    if host.count(":") == 1:
        name, port = host.rsplit(":", 1)
        if port.isdigit():
            host = name
    return host.rstrip(".")


def host_is_allowed(host_header, trusted_hosts):
    host = normalize_host_header(host_header)
    if not host:
        return False
    allowed = {
        normalize_host_header(value)
        for value in (trusted_hosts or [])
        if normalize_host_header(value)
    }
    return host in allowed


def auto_backup_job(app):
    with app.app_context():
        from services.postgres_backup import (
            apply_backup_retention,
            create_file_backup,
            create_postgres_backup,
        )

        create_postgres_backup()
        create_file_backup()
        apply_backup_retention()


def create_app(test_config=None):
    app = Flask(
        __name__,
        static_folder="../frontend",
        static_url_path=""
    )

    # Load Flask config
    app.config.from_object(get_config())
    if test_config:
        app.config.update(test_config)
    database_backend = app.config.get("DATABASE_BACKEND")
    if database_backend != "postgres":
        raise RuntimeError("The institutional application requires PostgreSQL.")
    database_uri = app.config.get("SQLALCHEMY_DATABASE_URI")
    testing = bool(app.config.get("TESTING"))
    if database_backend == "postgres":
        if not database_uri:
            raise RuntimeError(
                "DATABASE_BACKEND=postgres requires an explicit DATABASE_URL."
            )
        try:
            database_driver = make_url(database_uri).get_backend_name()
        except (ArgumentError, TypeError):
            raise RuntimeError("DATABASE_URL is not a valid SQLAlchemy URL.") from None
        if database_driver != "postgresql" and not (
            testing and database_driver == "sqlite"
        ):
            raise RuntimeError(
                "DATABASE_BACKEND=postgres requires a PostgreSQL DATABASE_URL."
            )

    CORS(app, origins=app.config["CORS_ORIGINS"], supports_credentials=False)

    # Init extensions
    bcrypt.init_app(app)
    jwt.init_app(app)
    limiter.init_app(app)
    if database_backend == "postgres":
        if database_driver == "sqlite":
            app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
                "pool_pre_ping": True,
            }
        db.init_app(app)
        migrate.init_app(app, db)

    @app.after_request
    def add_security_headers(response):
        for header, value in app.config["SECURITY_HEADERS"].items():
            response.headers.setdefault(header, value)
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return response

    @app.before_request
    def enforce_request_limits():
        # Flask's MAX_CONTENT_LENGTH is enforced before the view executes.
        if not testing:
            trusted_hosts = app.config.get("TRUSTED_HOSTS") or []
            if "*" in trusted_hosts:
                abort(421)
            if not host_is_allowed(request.host, trusted_hosts):
                abort(421)
        return None

    @app.get("/health/live")
    def liveness():
        return {"status": "ok"}, 200

    @app.get("/health/ready")
    def readiness():
        try:
            with db.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            ratelimit_uri = app.config.get("RATELIMIT_STORAGE_URI") or ""
            if ratelimit_uri.startswith(("redis://", "rediss://")):
                import redis

                redis_client = redis.Redis.from_url(
                    ratelimit_uri,
                    socket_connect_timeout=2,
                    socket_timeout=2,
                )
                redis_client.ping()
            return {"status": "ready", "database": "postgresql"}, 200
        except Exception:
            return {"status": "not-ready", "database": "postgresql"}, 503

    # Import models to register them with SQLAlchemy
    if app.config.get("SQLALCHEMY_DATABASE_URI"):
        from models import relational  # noqa: F401

    if database_backend == "postgres" and not testing:
        with app.app_context():
            try:
                with db.engine.connect() as connection:
                    connection.execute(text("SELECT 1"))
            except SQLAlchemyError as exc:
                raise RuntimeError(
                    "Unable to connect using the configured PostgreSQL DATABASE_URL "
                    f"({type(exc).__name__})."
                ) from None

    # Register blueprints
    from routes.auth_routes import auth_bp
    from routes.manager_routes import manager_bp
    from routes.admin_routes import admin_bp
    from routes.teacher_routes import teacher_bp
    from routes.student_routes import student_bp
    from routes.settings_routes import settings_bp
    from routes.librarian_routes import librarian_bp
    from routes.setup_routes import setup_bp

    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(manager_bp, url_prefix="/manager")
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(teacher_bp, url_prefix="/teacher")
    app.register_blueprint(student_bp, url_prefix="/student")
    app.register_blueprint(settings_bp, url_prefix="/settings")
    app.register_blueprint(librarian_bp, url_prefix="/librarian")
    app.register_blueprint(setup_bp, url_prefix="/setup")

    app.config["BACKUP_JOB"] = auto_backup_job
    if not app.config.get("TESTING"):
        if app.config.get("AUTO_BACKUP_ENABLED"):
            schedule_backup(app, "daily", "00:00", auto_backup_job)
        else:
            from models.relational import SystemSetting

            with app.app_context():
                if db.engine.dialect.name == "postgresql" and inspect(
                    db.engine
                ).has_table("system_settings"):
                    setting = db.session.scalars(
                        select(SystemSetting).where(
                            SystemSetting.organization_id.is_(None),
                            SystemSetting.key == "backup_schedule",
                        )
                    ).first()
                    if setting and setting.value.get("enabled"):
                        schedule_backup(
                            app,
                            setting.value.get("frequency", "daily"),
                            setting.value.get("time", "00:00"),
                            auto_backup_job,
                        )

    # Frontend route
    @app.route("/")
    def root():
        return app.send_static_file("index.html")

    # JWT error handlers
    @jwt.expired_token_loader
    def expired_token_callback(jwt_header, jwt_payload):
        return {"error": "Token has expired", "code": "token_expired"}, 401

    @jwt.invalid_token_loader
    def invalid_token_callback(error):
        return {"error": "Invalid token", "code": "invalid_token"}, 401

    @jwt.unauthorized_loader
    def missing_token_callback(error):
        return {"error": "Authorization token is missing", "code": "missing_token"}, 401

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True, use_reloader=False)
