# app.py (UPDATED)

from datetime import datetime
from flask import Flask, jsonify, send_from_directory
from flask_cors import CORS
from apscheduler.schedulers.background import BackgroundScheduler
from routes.manager_routes import generate_backup
from config import Config
from extensions import mongo, bcrypt, jwt, limiter
import os

scheduler = BackgroundScheduler()

def auto_backup_job():
    backup = generate_backup()
    mongo.db.backups.insert_one({
        "created_at": datetime.utcnow(),
        "data": backup
    })

scheduler.add_job(auto_backup_job, 'interval', days=1)
scheduler.start()


def create_app():
    app = Flask(
        __name__,
        static_folder="../frontend",       # Serve frontend assets
        static_url_path=""                 # Makes /index.html & /assets/... available
    )

    # Load Flask config
    app.config.from_object(Config)

    # CORS must allow credentials when using cookie-based JWT
    CORS(app, supports_credentials=True)

    # Init extensions
    mongo.init_app(app)
    bcrypt.init_app(app)
    jwt.init_app(app)
    limiter.init_app(app)

    # -----------------------------
    # 🔥 API ROUTES
    # -----------------------------
    from routes.manager_routes import manager_bp
    from routes.auth_routes import auth_bp
    from routes.admin_routes import admin_bp
    from routes.teacher_routes import teacher_bp
    from routes.student_routes import student_bp
    from routes.settings_routes import settings_bp


    app.register_blueprint(manager_bp, url_prefix="/manager")
    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(teacher_bp, url_prefix="/teacher")
    app.register_blueprint(student_bp, url_prefix="/student")
    app.register_blueprint(settings_bp, url_prefix="/settings")


    # -----------------------------
    # 🔥 FRONTEND ROUTE
    # -----------------------------
    @app.route("/")
    def root():
        return app.send_static_file("index.html")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True, use_reloader=False)

