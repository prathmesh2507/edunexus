"""Initialize an institutional PostgreSQL database using Alembic migrations."""

import argparse
import os
from pathlib import Path

from dotenv import load_dotenv


def initialize_database():
    load_dotenv(Path(__file__).with_name(".env"))
    os.environ["DATABASE_BACKEND"] = "postgres"

    from app import create_app
    from database.initialization import initialize_postgres

    app = create_app()
    initialize_postgres(app)

    upload_folder = Path(app.config["UPLOAD_FOLDER"])
    upload_folder.mkdir(parents=True, exist_ok=True)
    print("PostgreSQL migrations and safe reference-data initialization completed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    initialize_database()
