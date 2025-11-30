# config.py  – Bearer token based JWT (no cookies)

from datetime import timedelta
import os


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "super-secret-dev-key")
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "super-jwt-secret-dev-key")
    MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/edunexus")

    
    # JWT will come ONLY from headers:  Authorization: Bearer <token>
    JWT_TOKEN_LOCATION = ["headers"]
    JWT_HEADER_NAME = "Authorization"
    JWT_HEADER_TYPE = "Bearer"

    # Access token: short lived (good security)
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=20)

    # Refresh token: long lived (user convenience)
    JWT_REFRESH_TOKEN_EXPIRES = timedelta(days=30)

    # (Optional but good)
    PROPAGATE_EXCEPTIONS = True
