# extensions.py

from flask_jwt_extended import JWTManager
from flask_limiter import Limiter
from flask_migrate import Migrate
from flask_pymongo import PyMongo
from flask_bcrypt import Bcrypt
from flask_limiter.util import get_remote_address
from flask_sqlalchemy import SQLAlchemy

jwt = JWTManager()
mongo = PyMongo()
db = SQLAlchemy()
migrate = Migrate()
<<<<<<< HEAD
=======

# REAL Flask-Bcrypt instance
>>>>>>> d37af55a6e65b90a7120bd3bd0d783082491f8f2
bcrypt = Bcrypt()
limiter = Limiter(key_func=get_remote_address)
