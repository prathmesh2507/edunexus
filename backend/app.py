# Flask application factory.

from datetime import datetime

from flask import Flask
from flask_cors import CORS
<<<<<<< HEAD
from config import get_config
from extensions import db, migrate, mongo, bcrypt, jwt, limiter
from utils.backup_scheduler import schedule_backup


def auto_backup_job(app):
    with app.app_context():
        from routes.manager_routes import generate_backup

        mongo.db.backups.insert_one(
            {
                "created_at": datetime.utcnow(),
                "data": generate_backup(),
            }
        )


=======
from routes.manager_routes import generate_backup
from config import get_config
from extensions import db, migrate, mongo, bcrypt, jwt, limiter
from utils.backup_scheduler import scheduler, schedule_backup
import os

def auto_backup_job(app):
    with app.app_context():
        backup = generate_backup()
        mongo.db.backups.insert_one({
            "created_at": datetime.utcnow(),
            "data": backup,
        })


>>>>>>> d37af55a6e65b90a7120bd3bd0d783082491f8f2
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
<<<<<<< HEAD
=======
    app.config["BACKUP_JOB"] = auto_backup_job
>>>>>>> d37af55a6e65b90a7120bd3bd0d783082491f8f2

    CORS(app, origins=app.config["CORS_ORIGINS"], supports_credentials=False)

    # Init extensions
    mongo.init_app(app)
    bcrypt.init_app(app)
    jwt.init_app(app)
    limiter.init_app(app)
    if app.config.get("SQLALCHEMY_DATABASE_URI"):
        db.init_app(app)
        migrate.init_app(app, db)
<<<<<<< HEAD
=======
        from models import relational  # noqa: F401
>>>>>>> d37af55a6e65b90a7120bd3bd0d783082491f8f2

    # Import models to register them with SQLAlchemy
    if app.config.get("SQLALCHEMY_DATABASE_URI"):
        from models import relational  # noqa: F401

    # Register blueprints
    from routes.auth_routes import auth_bp
    from routes.manager_routes import manager_bp
    from routes.admin_routes import admin_bp
    from routes.teacher_routes import teacher_bp
    from routes.student_routes import student_bp
    from routes.settings_routes import settings_bp
    from routes.librarian_routes import librarian_bp

    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(manager_bp, url_prefix="/manager")
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(teacher_bp, url_prefix="/teacher")
    app.register_blueprint(student_bp, url_prefix="/student")
    app.register_blueprint(settings_bp, url_prefix="/settings")
    app.register_blueprint(librarian_bp, url_prefix="/librarian")

<<<<<<< HEAD
    app.config["BACKUP_JOB"] = auto_backup_job
=======
>>>>>>> d37af55a6e65b90a7120bd3bd0d783082491f8f2
    if not app.config.get("TESTING"):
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
