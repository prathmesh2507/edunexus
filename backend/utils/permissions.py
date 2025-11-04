# backend/utils/permissions.py
from functools import wraps
from flask import request, jsonify, current_app
from flask_jwt_extended import verify_jwt_in_request, get_jwt_identity
from bson.objectid import ObjectId

def role_required(allowed_roles):
    def wrapper(fn):
        @wraps(fn)
        def decorated(*args, **kwargs):
            verify_jwt_in_request()
            user_id = get_jwt_identity()
            db = current_app.mongo.db
            user = db.users.find_one({"_id": ObjectId(user_id)})
            if not user:
                return jsonify({"msg": "user not found"}), 404
            if user.get("role") not in allowed_roles:
                return jsonify({"msg": "insufficient permissions"}), 403
            return fn(*args, **kwargs)
        return decorated
    return wrapper
