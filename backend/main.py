from flask import Flask, render_template
from flask_cors import CORS
from extensions import mongo, jwt
from config import Config
from routes.auth_routes import auth_bp
from routes.manager_routes import manager_bp

app = Flask(__name__, template_folder="../frontend/templates", static_folder="../frontend/static")
app.config.from_object(Config)

CORS(app)
mongo.init_app(app)
jwt.init_app(app)

app.register_blueprint(auth_bp, url_prefix="/auth")
app.register_blueprint(manager_bp, url_prefix="/manager")

@app.route("/")
def home():
    return render_template("manager_dashboard.html")

if __name__ == "__main__":
    app.run(debug=True)
