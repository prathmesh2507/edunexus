from functools import wraps
from flask import jsonify
from flask_jwt_extended import get_jwt_identity

def role_required(required_role):
    """
    Restrict access to users with specific roles.
    Usage:
        @jwt_required()
        @role_required("Manager")
    """
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            current_user = get_jwt_identity()
            if not current_user or "role" not in current_user:
                return jsonify({"error": "Invalid token or user data"}), 401

            user_role = current_user["role"]

            if user_role != required_role:
                return jsonify({"error": f"Access denied: {required_role} role required"}), 403

            return fn(*args, **kwargs)
        return wrapper
    return decorator
