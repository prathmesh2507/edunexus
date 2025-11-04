from flask import Blueprint, request, jsonify
from flask_jwt_extended import create_access_token
from datetime import timedelta
from app import mongo, bcrypt   # ✅ use initialized mongo & bcrypt directly
import random

auth_bp = Blueprint("auth_bp", __name__)

@auth_bp.route("/register", methods=["POST"])
def register():
    data = request.get_json()
    full_name = data.get("full_name")
    email = data.get("email")
    password = data.get("password")
    role = data.get("role")
    username = data.get("username")


    if not all([full_name, email, password, role]):
        return jsonify({"error": "All fields are required"}), 400

    user_collection = mongo.db.users

    if user_collection.find_one({"email": email}):
        return jsonify({"error": "Email already exists"}), 400

    hashed_pw = bcrypt.generate_password_hash(password).decode("utf-8")

    base = (full_name.replace(" ", "")[:4]).upper()
    unique_id = base + str(random.randint(100000, 999999))

    user_doc = {
        "user_id": unique_id,
        "username": username,
        "full_name": full_name,
        "email": email,
        "password": hashed_pw,
        "role": role,
    }

    user_collection.insert_one(user_doc)

    return jsonify({
        "message": "Registration successful",
        "user_id": unique_id,
        "role": role
    }), 201


@auth_bp.route("/login", methods=["POST"])
def login():
    data = request.get_json()
    email = data.get("email")
    username = data.get("username")
    password = data.get("password")

    user_collection = mongo.db.users

    # ✅ Only include conditions that are provided
    conditions = []
    if email:
        conditions.append({"email": email})
    if username:
        conditions.append({"username": username})

    if not conditions:
        return jsonify({"error": "Provide either email or username"}), 400

    query = {"$or": conditions} if len(conditions) > 1 else conditions[0]
    user = user_collection.find_one(query)

    if not user:
        return jsonify({"error": "User not found"}), 404

    if not bcrypt.check_password_hash(user["password"], password):
        return jsonify({"error": "Invalid password"}), 401

    token = create_access_token(
        identity=user["user_id"],
        additional_claims={
            "role": user["role"],
            "email": user["email"]
        },
        expires_delta=timedelta(hours=24)
    )

    return jsonify({
        "message": "Login successful",
        "token": token,
        "user": {
            "user_id": user["user_id"],
            "full_name": user["full_name"],
            "email": user["email"],
            "role": user["role"]
        }
    }), 200
