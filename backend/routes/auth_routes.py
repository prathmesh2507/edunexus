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
from extensions import mongo, bcrypt
from flask_jwt_extended import decode_token
from datetime import datetime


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
    name = data.get("name") or ""
    role = data.get("role") or "Student"

    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    existing = mongo.db.users.find_one({"email": email})
    if existing:
        return jsonify({"error": "User with that email already exists"}), 409

    hashed = bcrypt.generate_password_hash(password)
    if isinstance(hashed, bytes):
        hashed = hashed.decode("utf-8")

    user_doc = {
        "email": email,
        "password": hashed,
        "name": name,
        "role": role,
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
    user_id = jwt_data["sub"]
    current_jti = jwt_data["jti"]

    # Find token in DB
    token_doc = mongo.db.refresh_tokens.find_one({"jti": current_jti})
    if not token_doc or token_doc.get("revoked"):
        return jsonify({"error": "Refresh token invalid or revoked"}), 401

    if token_doc["expires_at"] < datetime.utcnow():
        return jsonify({"error": "Refresh token expired"}), 401

    # Get user
    user = mongo.db.users.find_one({"_id": ObjectId(user_id)})
    if not user:
        return jsonify({"error": "User not found"}), 404

    role = user.get("role", "Student")

    # ----------------------------------------------------------
    # 🔥 Generate new tokens (ROTATION)
    # ----------------------------------------------------------
    new_access = create_access_token(
        identity=user_id,
        additional_claims={"role": role}
    )
    new_refresh = create_refresh_token(identity=user_id)
    new_jti = get_jti(new_refresh)

    # Revoke old refresh token
    mongo.db.refresh_tokens.update_one(
        {"jti": current_jti},
        {"$set": {"revoked": True, "replaced_by": new_jti}}
    )

    # Insert new refresh token
    mongo.db.refresh_tokens.insert_one({
        "jti": new_jti,
        "user_id": user_id,
        "created_at": datetime.utcnow(),
        "expires_at": datetime.utcnow() + current_app.config["JWT_REFRESH_TOKEN_EXPIRES"],
        "revoked": False,
        "replaced_by": None
    })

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



# =====================================================
# 🔵 LOGOUT (Revoke all refresh tokens for this user)
# =====================================================
@auth_bp.route("/logout", methods=["POST"])
@jwt_required(optional=True)
def logout():
    uid = get_jwt_identity()

    if uid:
        mongo.db.refresh_tokens.update_many(
            {"user_id": str(uid), "revoked": False},
            {"$set": {"revoked": True}}
        )

    return jsonify({"status": "ok", "message": "Logged out"}), 200
