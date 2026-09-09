# auth_routes.py – Secure JWT (NO Cookies) + Refresh Token Rotation

from datetime import datetime, timedelta
from bson import ObjectId
from flask import Blueprint, jsonify, request, current_app
from flask_jwt_extended import (
    create_access_token,
    create_refresh_token,
    jwt_required,
    get_jwt_identity,
    get_jwt,
    get_jti,
)
from pymongo import ReturnDocument
from uuid import uuid4
from extensions import mongo, bcrypt
from flask_jwt_extended import decode_token
auth_bp = Blueprint("auth", __name__)


# -----------------------------------------
# 🔹 Clean user output for frontend
# -----------------------------------------
def _sanitize_user(u: dict) -> dict:
    user = dict(u)
    if "_id" in user:
        user["id"] = str(user["_id"])
        user.pop("_id", None)
    user.pop("password", None)
    return user


# =====================================================
# 🔵 REGISTER
# =====================================================
@auth_bp.route("/register", methods=["POST"])
def register():
    data = request.get_json(force=True, silent=True)
    if not data:
        return jsonify({"error": "Invalid JSON payload"}), 400

    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    name = (data.get("full_name") or data.get("name") or "").strip()
    if len(password) < 8:
        return jsonify({"error": "Password must be at least 8 characters"}), 422

    if not email or not password or not name:
        return jsonify({"error": "Name, email, and password are required"}), 400

    existing = mongo.db.users.find_one({"email": email})
    if existing:
        return jsonify({"error": "User with that email already exists"}), 409

    hashed = bcrypt.generate_password_hash(password)
    if isinstance(hashed, bytes):
        hashed = hashed.decode("utf-8")

    user_doc = {
        "user_id": f"STU-{uuid4().hex[:12].upper()}",
        "email": email,
        "password": hashed,
        "full_name": name,
        "role": "Student",
        "is_active": True,
        "created_at": datetime.utcnow(),
    }

    result = mongo.db.users.insert_one(user_doc)
    user_doc["_id"] = result.inserted_id

    return jsonify({"status": "ok", "user": _sanitize_user(user_doc)}), 201


# =====================================================
# 🔵 LOGIN (Generate Access + Refresh + Store Refresh in DB)
# =====================================================
@auth_bp.route("/login", methods=["POST"])
def login():
    data = request.get_json(force=True, silent=True)
    if not data:
        return jsonify({"error": "Invalid JSON payload"}), 400

    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    user = mongo.db.users.find_one({"email": email})
    if not user:
        return jsonify({"error": "Invalid credentials"}), 401

    if not user.get("is_active", True):
        return jsonify({
             "error": "Account disabled. Contact administrator."
        }), 403

    stored_hash = user.get("password")
    if not bcrypt.check_password_hash(stored_hash, password):
        return jsonify({"error": "Invalid credentials"}), 401

    user_id = str(user["_id"])
    role = user.get("role", "Student")

    # ----------------------------------------------------------
    # 🔥 Generate access + refresh tokens
    # ----------------------------------------------------------
    public_id = user.get("user_id") or str(user["_id"])
    access_token = create_access_token(
        identity=public_id,
        additional_claims={"role": role}
    )
    refresh_token = create_refresh_token(identity=public_id)

    # ----------------------------------------------------------
    # 🔥 STORE ACCESS SESSION (REQUIRED by auth_middleware)
    # ----------------------------------------------------------
    decoded_access = decode_token(access_token)
    access_jti = decoded_access["jti"]

    mongo.db.sessions.insert_one({
     "jti": access_jti,
     "user_id": user_id,
     "role": role,
     "revoked": False,
     "created_at": datetime.utcnow()})


    

    # ----------------------------------------------------------
    # 🔥 Store refresh token (with jti) in DB
    # ----------------------------------------------------------
    refresh_jti = get_jti(refresh_token)
    mongo.db.refresh_tokens.insert_one({
        "jti": refresh_jti,
        "user_id": user_id,
        "public_id": public_id,
        "created_at": datetime.utcnow(),
        "expires_at": datetime.utcnow() + current_app.config["JWT_REFRESH_TOKEN_EXPIRES"],
        "revoked": False,
        "replaced_by": None
    })

    return jsonify({
        "status": "ok",
        "message": "Login successful",
        "access_token": access_token,
        "refresh_token": refresh_token,
        "user": _sanitize_user(user),
    }), 200


# =====================================================
# 🔵 REFRESH TOKEN (Rotation + Blacklist)
# =====================================================
@auth_bp.route("/refresh", methods=["POST"])
@jwt_required(refresh=True)
def refresh():
    jwt_data = get_jwt()
    public_id = jwt_data["sub"]
    current_jti = jwt_data["jti"]

    token_doc = mongo.db.refresh_tokens.find_one_and_update(
        {"jti": current_jti, "revoked": False},
        {"$set": {"revoked": True}},
        return_document=ReturnDocument.BEFORE,
    )
    if not token_doc:
        return jsonify({"error": "Refresh token invalid or revoked"}), 401

    if token_doc.get("expires_at") and token_doc["expires_at"] < datetime.utcnow():
        return jsonify({"error": "Refresh token expired"}), 401

    user_object_id = token_doc.get("user_id")
    user = None
    if user_object_id and ObjectId.is_valid(str(user_object_id)):
        user = mongo.db.users.find_one({"_id": ObjectId(str(user_object_id))})
    if not user:
        user = mongo.db.users.find_one({"user_id": public_id})
    if not user:
        return jsonify({"error": "User not found"}), 404
    if not user.get("is_active", True):
        return jsonify({"error": "Account disabled. Contact administrator."}), 403

    role = user.get("role", "Student")
    public_id = user.get("user_id") or str(user["_id"])

    new_access = create_access_token(
        identity=public_id,
        additional_claims={"role": role}
    )
    new_refresh = create_refresh_token(identity=public_id)
    new_access_jti = get_jti(new_access)
    new_jti = get_jti(new_refresh)

    user_id = str(user["_id"])
    mongo.db.sessions.insert_one({
        "jti": new_access_jti,
        "user_id": user_id,
        "role": role,
        "revoked": False,
        "created_at": datetime.utcnow(),
    })

    mongo.db.refresh_tokens.insert_one({
        "jti": new_jti,
        "user_id": user_id,
        "public_id": public_id,
        "created_at": datetime.utcnow(),
        "expires_at": datetime.utcnow() + current_app.config["JWT_REFRESH_TOKEN_EXPIRES"],
        "revoked": False,
        "replaced_by": None
    })
    mongo.db.refresh_tokens.update_one(
        {"jti": current_jti},
        {"$set": {"replaced_by": new_jti}}
    )

    return jsonify({
        "status": "ok",
        "access_token": new_access,
        "refresh_token": new_refresh
    }), 200


# =====================================================
# 🔵 CURRENT USER
# =====================================================
@auth_bp.route("/me", methods=["GET"])
@jwt_required()
def me():
    identity = get_jwt_identity()

    # identity is user_id (ADMxxxx) OR ObjectId string
    user = mongo.db.users.find_one(
        {"user_id": identity}
    ) or mongo.db.users.find_one(
        {"_id": ObjectId(identity)} if ObjectId.is_valid(identity) else {}
    )

    if not user:
        return jsonify({"error": "User not found"}), 404

    return jsonify(_sanitize_user(user)), 200


@auth_bp.route("/change-password", methods=["POST"])
@jwt_required()
def change_password():
    identity = get_jwt_identity()
    user = mongo.db.users.find_one({"user_id": identity})
    if not user and ObjectId.is_valid(str(identity)):
        user = mongo.db.users.find_one({"_id": ObjectId(str(identity))})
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

    hashed = bcrypt.generate_password_hash(new_password)
    if isinstance(hashed, bytes):
        hashed = hashed.decode("utf-8")
    user_id = str(user["_id"])
    mongo.db.users.update_one({"_id": user["_id"]}, {"$set": {"password": hashed}})
    mongo.db.sessions.update_many(
        {"user_id": user_id},
        {"$set": {"revoked": True, "revoked_at": datetime.utcnow()}},
    )
    mongo.db.refresh_tokens.update_many(
        {"user_id": user_id, "revoked": False},
        {"$set": {"revoked": True}},
    )
    return jsonify({"status": "ok", "message": "Password changed. Sign in again."}), 200



# =====================================================
# 🔵 LOGOUT (Revoke all refresh tokens for this user)
# =====================================================
@auth_bp.route("/logout", methods=["POST"])
@jwt_required(optional=True)
def logout():
    uid = get_jwt_identity()

    if uid:
        claims = get_jwt()
        session = mongo.db.sessions.find_one({"jti": claims.get("jti")})
        if session:
            mongo.db.sessions.update_one(
                {"jti": claims["jti"]},
                {"$set": {"revoked": True, "revoked_at": datetime.utcnow()}},
            )
        refresh_query = {"public_id": str(uid), "revoked": False}
        if session and session.get("user_id"):
            refresh_query = {
                "$or": [
                    {"public_id": str(uid), "revoked": False},
                    {"user_id": session["user_id"], "revoked": False},
                ]
            }
        mongo.db.refresh_tokens.update_many(
            refresh_query,
            {"$set": {"revoked": True}}
        )

    return jsonify({"status": "ok", "message": "Logged out"}), 200
