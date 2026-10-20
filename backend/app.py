# Flask application factory.

from datetime import datetime

from flask import Flask
from flask_cors import CORS
from sqlalchemy import inspect, select, text
from config import get_config
from extensions import db, migrate, mongo, bcrypt, jwt, limiter
from utils.backup_scheduler import schedule_backup


def auto_backup_job(app):
    with app.app_context():
        if app.config.get("DATABASE_BACKEND") == "postgres":
            from services.postgres_backup import create_postgres_backup

            create_postgres_backup()
            return

        from routes.manager_routes import generate_backup

        mongo.db.backups.insert_one(
            {
                "created_at": datetime.utcnow(),
                "data": generate_backup(),
            }
        )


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
    if app.config.get("DATABASE_BACKEND") not in {"mongodb", "postgres"}:
        raise RuntimeError("DATABASE_BACKEND must be either 'mongodb' or 'postgres'.")
    if (
        app.config.get("DATABASE_BACKEND") == "postgres"
        and not app.config.get("SQLALCHEMY_DATABASE_URI")
    ):
        raise RuntimeError(
            "DATABASE_BACKEND=postgres requires DATABASE_URL or TEST_DATABASE_URL."
        )

    CORS(app, origins=app.config["CORS_ORIGINS"], supports_credentials=False)

    # Init extensions
    mongo.init_app(app)
    bcrypt.init_app(app)
    jwt.init_app(app)
    limiter.init_app(app)
    if app.config.get("SQLALCHEMY_DATABASE_URI"):
        if str(app.config["SQLALCHEMY_DATABASE_URI"]).startswith("sqlite"):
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
        return None

    @app.get("/health/live")
    def liveness():
        return {"status": "ok"}, 200

    @app.get("/health/ready")
    def readiness():
        if app.config.get("DATABASE_BACKEND") == "postgres":
            try:
                with db.engine.connect() as connection:
                    connection.execute(text("SELECT 1"))
                return {"status": "ready", "database": "postgresql"}, 200
            except Exception:
                return {"status": "not-ready", "database": "postgresql"}, 503
        try:
            mongo.db.command("ping")
            return {"status": "ready", "database": "mongodb"}, 200
        except Exception:
            return {"status": "not-ready", "database": "mongodb"}, 503

    # Import models to register them with SQLAlchemy
    if app.config.get("SQLALCHEMY_DATABASE_URI"):
        from models import relational  # noqa: F401

    if (
        app.config.get("DATABASE_BACKEND") == "postgres"
        and not app.config.get("TESTING")
    ):
        with app.app_context():
            if db.engine.dialect.name != "postgresql":
                raise RuntimeError(
                    "DATABASE_BACKEND=postgres requires a PostgreSQL database URL; "
                    "SQLite is not an integration-test substitute."
                )
            with db.engine.connect() as connection:
                connection.execute(text("SELECT 1"))

    # Register blueprints
    from routes.auth_routes import auth_bp
    from routes.manager_routes import manager_bp
    from routes.admin_routes import admin_bp
    from routes.teacher_routes import teacher_bp
    from routes.student_routes import student_bp
    from routes.settings_routes import settings_bp
    from routes.librarian_routes import librarian_bp
    from routes.setup_routes import setup_bp
    from routes.platform_routes import platform_bp

    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(manager_bp, url_prefix="/manager")
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(teacher_bp, url_prefix="/teacher")
    app.register_blueprint(student_bp, url_prefix="/student")
    app.register_blueprint(settings_bp, url_prefix="/settings")
    app.register_blueprint(librarian_bp, url_prefix="/librarian")
    app.register_blueprint(setup_bp, url_prefix="/setup")
    app.register_blueprint(platform_bp, url_prefix="/platform")

    app.config["BACKUP_JOB"] = auto_backup_job
    if (
        not app.config.get("TESTING")
        and app.config.get("DATABASE_BACKEND") != "postgres"
    ):
        settings = mongo.db.backup_settings.find_one({"_id": "system"}, {"_id": 0})
        if settings and settings.get("enabled"):
            schedule_backup(
                app,
                settings.get("frequency", "daily"),
                settings.get("time", "00:00"),
                auto_backup_job,
            )
        elif app.config.get("AUTO_BACKUP_ENABLED"):
            schedule_backup(app, "daily", "00:00", auto_backup_job)
    elif (
        not app.config.get("TESTING")
        and app.config.get("DATABASE_BACKEND") == "postgres"
    ):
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
