# backend/middleware/auth_middleware.py
from functools import wraps
from flask import jsonify
from flask_jwt_extended import verify_jwt_in_request, get_jwt

def jwt_required_custom(fn):
    """Basic JWT verification"""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            verify_jwt_in_request()
        except Exception as e:
            return jsonify({"error": f"Unauthorized access: {str(e)}"}), 401
        return fn(*args, **kwargs)
    return wrapper


def role_required(*allowed_roles):
    """
    Role-based route protection decorator.
    Example: @role_required("Manager", "Admin")
    """
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            try:
                verify_jwt_in_request()
                claims = get_jwt()
                user_role = claims.get("role")

                if user_role not in allowed_roles:
                    return jsonify({"error": "Access denied: insufficient permissions"}), 403

                return fn(*args, **kwargs)
            except Exception as e:
                return jsonify({"error": f"Authorization error: {str(e)}"}), 401
        return wrapper
    return decorator
