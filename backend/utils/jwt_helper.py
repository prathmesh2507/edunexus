# backend/utils/jwt_helper.py
from flask_jwt_extended import create_access_token
from datetime import timedelta

def generate_jwt_token(user_id, role):
    """
    Generate JWT access token for authentication.
    Identity (subject) must be a string.
    Role is added as an extra claim.
    """
    expires = timedelta(hours=24)
    token = create_access_token(
        identity=str(user_id),  # subject must be string
        additional_claims={"role": role},  # store role separately
        expires_delta=expires
    )
    return token
