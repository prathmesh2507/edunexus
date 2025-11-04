import os

class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY") or "super-secret-key"
    
    # ✅ This is the important line:
    MONGO_URI = os.environ.get("MONGO_URI") or "mongodb://localhost:27017/edunexus"
    
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY") or "jwt-secret-key"
    JWT_TOKEN_LOCATION = ["headers", "json", "query_string"]
    JWT_HEADER_NAME = "Authorization"
    JWT_HEADER_TYPE = "Bearer"
    JWT_ACCESS_TOKEN_EXPIRES = 3600  # 1 hour