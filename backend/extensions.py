# extensions.py

from flask_jwt_extended import JWTManager
from flask_limiter import Limiter
from flask_pymongo import PyMongo
from flask_bcrypt import Bcrypt        # ✔ CORRECT bcrypt module
from flask_limiter.util import get_remote_address

jwt = JWTManager()
mongo = PyMongo()

# REAL Flask-Bcrypt instance
bcrypt = Bcrypt()

# Rate Limiter
limiter = Limiter(key_func=get_remote_address)

