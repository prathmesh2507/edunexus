# backend/models/user_model.py
from datetime import datetime
from flask import current_app

def get_user_collection():
    """Safely get the MongoDB users collection."""
    mongo = current_app.extensions.get('pymongo')
    if not mongo:
        raise RuntimeError("MongoDB not initialized. Call this function after app context is created.")
    return mongo.cx[current_app.config['MONGO_URI'].rsplit('/', 1)[-1]].users





def create_user_document(data):
    """
    Expected data keys:
    full_name, email, username, password, role, department_id (optional)
    """
    return {
        "user_id": data.get("user_id"),
        "full_name": data.get("full_name"),
        "email": data.get("email"),
        "username": data.get("username"),
        "password": data.get("password"),  # already hashed
        "role": data.get("role"),          # Manager, Admin, Teacher, Student, Librarian
        "department_id": data.get("department_id"),
        "created_at": datetime.utcnow(),
        "updated_at": datetime.utcnow(),
        "is_active": True
    }
