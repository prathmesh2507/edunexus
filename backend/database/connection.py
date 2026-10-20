"""Compatibility access to the institutional SQLAlchemy extension."""

from extensions import db


def init_db(app):
    """Initialize the PostgreSQL-backed SQLAlchemy extension for an app."""
    db.init_app(app)
    return db
