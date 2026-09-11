# init_database.py
"""
Database Initialization Script
Creates collections and indexes for the EduNexus application
"""

from pymongo import MongoClient, ASCENDING, DESCENDING, TEXT
from datetime import datetime
import os
from dotenv import load_dotenv


def init_database(mongo_uri="mongodb://localhost:27017/edunexus"):
    """
    Initialize database with collections and indexes

    Args:
        mongo_uri: MongoDB connection URI
    """
    print("Connecting to MongoDB...")
    client = MongoClient(mongo_uri)
    db = client.get_database()

    print(f"Connected to database: {db.name}")

    # Collection configurations with indexes
    collections_config = {
        "users": [
            ("user_id", ASCENDING, {"unique": True}),
            ("email", ASCENDING, {"unique": True}),
            ("role", ASCENDING),
            ("department", ASCENDING),
            ("enrolled_courses", ASCENDING)
        ],

        "courses": [
            ("course_id", ASCENDING, {"unique": True}),
            ("course_name", TEXT),
            ("department", ASCENDING),
            ("semester", ASCENDING)
        ],

        "attendance": [
            ("student_id", ASCENDING),
            ("course_id", ASCENDING),
            ("teacher_id", ASCENDING),
            ("date", ASCENDING),
            ("status", ASCENDING),
            (["student_id", "course_id", "date", "period"], ASCENDING, {"unique": True})
        ],

        "marks": [
            ("student_id", ASCENDING),
            ("course_id", ASCENDING),
            ("teacher_id", ASCENDING),
            ("assessment", ASCENDING),
            ("date", DESCENDING)
        ],

        "teacher_assignments": [
            ("teacher_id", ASCENDING),
            ("course_id", ASCENDING),
            (["teacher_id", "course_id"], ASCENDING, {"unique": True})
        ],

        "resources": [
            ("file_id", ASCENDING, {"unique": True}),
            ("uploaded_by", ASCENDING),
            ("related_id", ASCENDING),
            ("resource_type", ASCENDING),
            ("is_active", ASCENDING),
            ("uploaded_at", DESCENDING)
        ],

        "announcements": [
            ("announcement_id", ASCENDING, {"unique": True}),
            ("course_id", ASCENDING),
            ("created_by", ASCENDING),
            ("created_at", DESCENDING),
            ("is_active", ASCENDING)
        ],

        "messages": [
            ("sender_id", ASCENDING),
            ("receiver_id", ASCENDING),
            ("timestamp", DESCENDING)
        ],

        "update_requests": [
            ("student_id", ASCENDING),
            ("teacher_id", ASCENDING),
            ("status", ASCENDING),
            ("requested_at", DESCENDING)
        ],

        "logs": [
            ("by", ASCENDING),
            ("timestamp", DESCENDING),
            ("action", TEXT)
        ],

        "books": [
            ("book_id", ASCENDING, {"unique": True}),
            ("isbn", ASCENDING),
            ("title", TEXT),
            ("author", TEXT),
            ("category", ASCENDING),
            ("is_active", ASCENDING)
        ],

        "book_issues": [
            ("book_id", ASCENDING),
            ("student_id", ASCENDING),
            ("status", ASCENDING),
            ("issue_date", DESCENDING),
            ("due_date", ASCENDING)
        ],

        "book_fines": [
            ("student_id", ASCENDING),
            ("book_id", ASCENDING),
            ("status", ASCENDING),
            ("created_at", DESCENDING)
        ],

        "backups": [
            ("created_at", DESCENDING)
        ],

        "departments": [
            ("department_key", ASCENDING, {"unique": True}),
            ("department_name", TEXT)
        ]
    }

    print("\nCreating collections and indexes...")

    for collection_name, indexes in collections_config.items():
        # Create collection if it doesn't exist
        if collection_name not in db.list_collection_names():
            db.create_collection(collection_name)
            print(f"✓ Created collection: {collection_name}")
        else:
            print(f"  Collection already exists: {collection_name}")

        collection = db[collection_name]

        # Create indexes
        for index_config in indexes:
            if isinstance(index_config[0], list):
                # Compound index
                index_fields = [(field, index_config[1]) for field in index_config[0]]
                options = index_config[2] if len(index_config) > 2 else {}
                try:
                    collection.create_index(index_fields, **options)
                    print(f"  ✓ Created compound index on {collection_name}: {index_config[0]}")
                except Exception as e:
                    print(f"  ! Index already exists or error: {collection_name} - {index_config[0]}")
            else:
                # Single field index
                field_name = index_config[0]
                direction = index_config[1]
                options = index_config[2] if len(index_config) > 2 else {}

                try:
                    collection.create_index([(field_name, direction)], **options)
                    print(f"  ✓ Created index on {collection_name}.{field_name}")
                except Exception as e:
                    print(f"  ! Index already exists or error: {collection_name}.{field_name}")

    print("\n" + "="*60)
    print("Database initialization completed!")
    print("="*60)

    # Print collection statistics
    print("\nCollection Statistics:")
    for collection_name in sorted(collections_config.keys()):
        count = db[collection_name].count_documents({})
        indexes = len(list(db[collection_name].list_indexes()))
        print(f"  {collection_name:25} {count:6} documents, {indexes} indexes")

    return db


def create_sample_data(db):
    """
    Create sample data for testing (optional)

    Args:
        db: MongoDB database instance
    """
    print("\n" + "="*60)
    print("Creating sample data...")
    print("="*60)

    # Sample departments
    departments = [
        {"department_key": "CSE", "department_name": "Computer Science and Engineering"},
        {"department_key": "ECE", "department_name": "Electronics and Communication Engineering"},
        {"department_key": "ME", "department_name": "Mechanical Engineering"},
        {"department_key": "CE", "department_name": "Civil Engineering"},
        {"department_key": "EE", "department_name": "Electrical Engineering"}
    ]

    if db.departments.count_documents({}) == 0:
        db.departments.insert_many(departments)
        print(f"✓ Created {len(departments)} departments")
    else:
        print("  Departments already exist")

    # Sample courses
    sample_courses = [
        {
            "course_id": "CSE101",
            "course_name": "Introduction to Programming",
            "department": "CSE",
            "semester": 1,
            "credits": 4
        },
        {
            "course_id": "CSE201",
            "course_name": "Data Structures and Algorithms",
            "department": "CSE",
            "semester": 3,
            "credits": 4
        },
        {
            "course_id": "MATH101",
            "course_name": "Engineering Mathematics I",
            "department": "CSE",
            "semester": 1,
            "credits": 4
        }
    ]

    if db.courses.count_documents({}) == 0:
        db.courses.insert_many(sample_courses)
        print(f"✓ Created {len(sample_courses)} sample courses")
    else:
        print("  Courses already exist")

    print("\nSample data creation completed!")


def create_upload_directories():
    """Create upload directory structure"""
    print("\n" + "="*60)
    print("Creating upload directories...")
    print("="*60)

    base_dir = os.path.dirname(__file__)
    upload_dirs = [
        os.path.join(base_dir, 'uploads'),
        os.path.join(base_dir, 'uploads', 'resources'),
        os.path.join(base_dir, 'uploads', 'profiles'),
        os.path.join(base_dir, 'uploads', 'documents'),
        os.path.join(base_dir, 'uploads', 'temp')
    ]

    for dir_path in upload_dirs:
        os.makedirs(dir_path, exist_ok=True)
        print(f"✓ Created directory: {dir_path}")

    # Create .gitkeep files
    for dir_path in upload_dirs:
        gitkeep_path = os.path.join(dir_path, '.gitkeep')
        if not os.path.exists(gitkeep_path):
            with open(gitkeep_path, 'w') as f:
                f.write('')

    print("\nUpload directories created successfully!")


if __name__ == "__main__":
    import sys

    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
    if "--postgres" in sys.argv:
        try:
            os.environ["DATABASE_BACKEND"] = "postgres"
            from app import app

            from database.initialization import initialize_postgres

            initialize_postgres(app)
            create_upload_directories()
            print("PostgreSQL migrations and safe platform initialization completed.")
            sys.exit(0)
        except Exception as e:
            print(f"\n✗ PostgreSQL initialization failed: {str(e)}")
            import traceback

            traceback.print_exc()
            sys.exit(1)

    # Get MongoDB URI from environment or use default
    mongo_uri = os.environ.get("MONGO_URI", "mongodb://localhost:27017/edunexus")

    print("="*60)
    print("EduNexus Database Initialization")
    print("="*60)
    print(f"MongoDB URI: {mongo_uri}")
    print(f"Date: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print("="*60)

    try:
        # Initialize database
        db = init_database(mongo_uri)

        # Create upload directories
        create_upload_directories()

        # Ask if user wants to create sample data
        if len(sys.argv) > 1 and sys.argv[1] == "--sample-data":
            create_sample_data(db)
        else:
            print("\nTip: Run with --sample-data flag to create sample test data")

        print("\n" + "="*60)
        print("✓ Database initialization completed successfully!")
        print("="*60)

    except Exception as e:
        print(f"\n✗ Error during initialization: {str(e)}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
