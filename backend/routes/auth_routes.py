# backend/routes/auth_routes.py
from flask import Blueprint, jsonify

auth_bp = Blueprint("auth_bp", __name__)

@auth_bp.route("/test", methods=["GET"])
def test_auth():
    return jsonify({"message": "Auth routes working!"}), 200
