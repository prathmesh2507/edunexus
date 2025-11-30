# middleware/auth_middleware.py
from functools import wraps
from flask import jsonify
from flask_jwt_extended import verify_jwt_in_request, get_jwt, get_jwt_identity
from extensions import mongo

def jwt_required_custom(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            verify_jwt_in_request()
        except Exception as e:
            return jsonify({"error": f"Unauthorized access: {str(e)}"}), 401
        # Check session is not revoked (blocklist)
        jti = get_jwt().get("jti")
        if not jti:
            return jsonify({"error": "Invalid token (no jti)"}), 401
        s = mongo.db.sessions.find_one({"jti": jti})
        if not s or s.get("revoked"):
            return jsonify({"error": "Session revoked or invalid"}), 401
        return fn(*args, **kwargs)
    return wrapper

def role_required(*allowed_roles):
    """
    Usage: @role_required("Manager", "Admin")
    """
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            try:
                verify_jwt_in_request()
                claims = get_jwt()
                role = claims.get("role")
                # fallback to identity structure
                if not role:
                    identity = get_jwt_identity()
                    role = identity.get("role") if isinstance(identity, dict) else None

                if role not in allowed_roles:
                    return jsonify({"error": "Access denied: insufficient permissions"}), 403

                # Check session not revoked
                jti = claims.get("jti")
                if not jti:
                    return jsonify({"error": "Invalid token (no jti)"}, 401)
                session = mongo.db.sessions.find_one({"jti": jti})
                if not session or session.get("revoked"):
                    return jsonify({"error": "Session revoked or invalid"}), 401

                return fn(*args, **kwargs)
            except Exception as e:
                return jsonify({"error": f"Authorization error: {str(e)}"}), 401
        return wrapper
    return decorator
