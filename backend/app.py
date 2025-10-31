# backend/app.py
import os
from flask import Flask, jsonify
from flask_pymongo import PyMongo
from dotenv import load_dotenv
from flask_cors import CORS

load_dotenv()

app = Flask(__name__)
CORS(app)

app.config["MONGO_URI"] = os.getenv("MONGO_URI")
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")
app.config["JWT_SECRET_KEY"] = os.getenv("JWT_SECRET_KEY")

mongo = PyMongo(app)  # provides mongo.db

@app.route("/ping", methods=["GET"])
def ping():
    try:
        # try a simple DB call
        db_names = mongo.cx.list_database_names()
        return jsonify({"status": "ok", "mongo_databases": db_names}), 200
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
