from flask import Flask, jsonify
from flask_cors import CORS
from config import Config
from extensions import mongo, bcrypt, jwt  # ✅ import from extensions

def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    CORS(app)

    # Initialize all extensions
    bcrypt.init_app(app)
    jwt.init_app(app)
    mongo.init_app(app)

    # Import blueprints *after* initializing extensions
    from routes.manager_routes import manager_bp
    from routes.auth_routes import auth_bp
    from routes.admin_routes import admin_bp
    from routes.teacher_routes import teacher_bp
    from routes.student_routes import student_bp


    app.register_blueprint(manager_bp, url_prefix="/manager")
    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(teacher_bp, url_prefix="/teacher")
    app.register_blueprint(student_bp, url_prefix="/student")


    @app.route("/ping")
    def ping():
        return jsonify({"status": "ok", "message": "EduNexus backend running"}), 200

    return app

if __name__ == "__main__":
    app = create_app()
    app.run(debug=True)
