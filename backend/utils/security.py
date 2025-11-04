# backend/utils/security.py
from flask_bcrypt import Bcrypt

bcrypt = Bcrypt()

def hash_password(password: str) -> str:
    """Hashes a plain text password"""
    return bcrypt.generate_password_hash(password).decode('utf-8')

def verify_password(password: str, hashed: str) -> bool:
    """Verifies a plain password against the hash"""
    return bcrypt.check_password_hash(hashed, password)
