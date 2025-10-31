# backend/app.py
from flask import Flask, jsonify
from flask_cors import CORS
from config.settings import Config
from database.connection import init_db
from utils.logger import log_event

def create_app():
    app = Flask(__name__)
    CORS(app)
    app.config.from_object(Config)

    # Initialize DB
    mongo = init_db(app)
    
    # Import and register routes
    from routes.auth_routes import auth_bp
    app.register_blueprint(auth_bp, url_prefix="/api/auth")

    @app.route("/ping")
    def ping():
        log_event("Health check endpoint called")
        return jsonify({"status": "ok", "message": "EduNexus backend is running"}), 200

    return app

if __name__ == "__main__":
    app = create_app()
    app.run(debug=True, port=5000)
