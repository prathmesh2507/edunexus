# backend/database/connection.py
from flask_pymongo import PyMongo

# Initialize the PyMongo object (no app bound yet)
mongo = PyMongo()

def init_db(app):
    """
    Initialize the MongoDB connection and return the mongo instance.
    This connects Flask to MongoDB using the URI from config.
    """
    mongo.init_app(app)
    return mongo
