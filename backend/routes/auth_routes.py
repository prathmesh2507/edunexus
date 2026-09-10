"""Authentication routes for the current MongoDB-backed application."""

from datetime import datetime
from uuid import uuid4

from bson import ObjectId
from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import (
    create_access_token,
    create_refresh_token,
    decode_token,
    get_jti,
    get_jwt,
    get_jwt_identity,
    jwt_required,
)
from pymongo import ReturnDocument

from extensions import bcrypt, mongo

auth_bp = Blueprint("auth", __name__)


def _sanitize_user(user):
    result = dict(user)
    if "_id" in result:
        result["id"] = str(result.pop("_id"))
    result.pop("password", None)
    return result


def _find_user(identity):
    user = mongo.db.users.find_one({"user_id": identity})
    if user:
        return user
    if ObjectId.is_valid(str(identity)):
        return mongo.db.users.find_one({"_id": ObjectId(str(identity))})
    return None


def _create_access_session(access_token, user, public_id):
    claims = decode_token(access_token)
    mongo.db.sessions.insert_one(
        {
            "jti": claims["jti"],
            "user_id": str(user["_id"]),
            "public_id": public_id,
            "role": user.get("role", "Student"),
            "revoked": False,
            "created_at": datetime.utcnow(),
        }
    )


def _create_refresh_record(refresh_token, user, public_id):
    mongo.db.refresh_tokens.insert_one(
        {
            "jti": get_jti(refresh_token),
            "user_id": str(user["_id"]),
            "public_id": public_id,
            "created_at": datetime.utcnow(),
            "expires_at": datetime.utcnow()
            + current_app.config["JWT_REFRESH_TOKEN_EXPIRES"],
            "revoked": False,
            "replaced_by": None,
        }
    )


@auth_bp.route("/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    full_name = (data.get("full_name") or data.get("name") or "").strip()
    if not email or not full_name or not password:
        return jsonify({"error": "Name, email, and password are required"}), 400
    if len(password) < 8:
        return jsonify({"error": "Password must be at least 8 characters"}), 422
    if mongo.db.users.find_one({"email": email}, {"_id": 1}):
        return jsonify({"error": "User with that email already exists"}), 409

    hashed_password = bcrypt.generate_password_hash(password)
    if isinstance(hashed_password, bytes):
        hashed_password = hashed_password.decode("utf-8")
    user = {
        "user_id": f"STU-{uuid4().hex[:12].upper()}",
        "email": email,
        "password": hashed_password,
        "full_name": full_name,
        "role": "Student",
        "is_active": True,
        "created_at": datetime.utcnow(),
    }
    result = mongo.db.users.insert_one(user)
    user["_id"] = result.inserted_id
    return jsonify({"status": "ok", "user": _sanitize_user(user)}), 201


@auth_bp.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    user = mongo.db.users.find_one({"email": email})
    if not user or not bcrypt.check_password_hash(user.get("password", ""), password):
        return jsonify({"error": "Invalid credentials"}), 401
    if not user.get("is_active", True):
        return jsonify({"error": "Account disabled. Contact administrator."}), 403

    public_id = user.get("user_id") or str(user["_id"])
    role = user.get("role", "Student")
    access_token = create_access_token(
        identity=public_id,
        additional_claims={"role": role},
    )
    refresh_token = create_refresh_token(identity=public_id)
    _create_access_session(access_token, user, public_id)
    _create_refresh_record(refresh_token, user, public_id)
    return jsonify(
        {
            "status": "ok",
            "message": "Login successful",
            "access_token": access_token,
            "refresh_token": refresh_token,
            "user": _sanitize_user(user),
        }
    ), 200


@auth_bp.route("/refresh", methods=["POST"])
@jwt_required(refresh=True)
def refresh():
    current_jti = get_jwt()["jti"]
    token_record = mongo.db.refresh_tokens.find_one_and_update(
        {"jti": current_jti, "revoked": False},
        {"$set": {"revoked": True}},
        return_document=ReturnDocument.BEFORE,
    )
    if not token_record:
        return jsonify({"error": "Refresh token invalid or revoked"}), 401
    if token_record.get("expires_at") and token_record["expires_at"] < datetime.utcnow():
        return jsonify({"error": "Refresh token expired"}), 401

    user = _find_user(token_record.get("public_id", ""))
    if not user and ObjectId.is_valid(str(token_record.get("user_id", ""))):
        user = mongo.db.users.find_one({"_id": ObjectId(token_record["user_id"])})
    if not user:
        return jsonify({"error": "User not found"}), 404
    if not user.get("is_active", True):
        return jsonify({"error": "Account disabled. Contact administrator."}), 403

    public_id = user.get("user_id") or str(user["_id"])
    access_token = create_access_token(
        identity=public_id,
        additional_claims={"role": user.get("role", "Student")},
    )
    refresh_token = create_refresh_token(identity=public_id)
    _create_access_session(access_token, user, public_id)
    _create_refresh_record(refresh_token, user, public_id)
    mongo.db.refresh_tokens.update_one(
        {"jti": current_jti},
        {"$set": {"replaced_by": get_jti(refresh_token)}},
    )
    return jsonify(
        {
            "status": "ok",
            "access_token": access_token,
            "refresh_token": refresh_token,
        }
    ), 200


@auth_bp.route("/me", methods=["GET"])
@auth_bp.route("/profile", methods=["GET"])
@jwt_required()
def me():
    user = _find_user(get_jwt_identity())
    if not user:
        return jsonify({"error": "User not found"}), 404
    return jsonify(_sanitize_user(user)), 200


@auth_bp.route("/change-password", methods=["POST"])
@jwt_required()
def change_password():
    user = _find_user(get_jwt_identity())
    if not user:
        return jsonify({"error": "User not found"}), 404
    data = request.get_json(silent=True) or {}
    current_password = data.get("current_password") or ""
    new_password = data.get("new_password") or ""
    if not current_password or not new_password:
        return jsonify({"error": "Current and new passwords are required"}), 422
    if len(new_password) < 8:
        return jsonify({"error": "New password must be at least 8 characters"}), 422
    if not bcrypt.check_password_hash(user.get("password", ""), current_password):
        return jsonify({"error": "Current password is incorrect"}), 403

    password_hash = bcrypt.generate_password_hash(new_password)
    if isinstance(password_hash, bytes):
        password_hash = password_hash.decode("utf-8")
    user_id = str(user["_id"])
    mongo.db.users.update_one({"_id": user["_id"]}, {"$set": {"password": password_hash}})
    mongo.db.sessions.update_many(
        {"user_id": user_id},
        {"$set": {"revoked": True, "revoked_at": datetime.utcnow()}},
    )
    mongo.db.refresh_tokens.update_many(
        {"user_id": user_id, "revoked": False},
        {"$set": {"revoked": True}},
    )
    return jsonify({"status": "ok", "message": "Password changed. Sign in again."}), 200


@auth_bp.route("/logout", methods=["POST"])
@jwt_required(optional=True)
def logout():
    identity = get_jwt_identity()
    if identity:
        claims = get_jwt()
        mongo.db.sessions.update_one(
            {"jti": claims.get("jti")},
            {"$set": {"revoked": True, "revoked_at": datetime.utcnow()}},
        )
        mongo.db.refresh_tokens.update_many(
            {"public_id": str(identity), "revoked": False},
            {"$set": {"revoked": True}},
        )
    return jsonify({"status": "ok", "message": "Logged out"}), 200
