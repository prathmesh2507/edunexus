# Database Setup Guide

## Current database status

The existing application routes and `init_database.py` still use MongoDB.
SQLAlchemy models for the PostgreSQL migration are being added in stages;
setting `DATABASE_URL` alone does not move application data or route traffic to
PostgreSQL. Do not remove the MongoDB service or its data until the route
migration and validation are complete.

The MongoDB setup instructions below remain the supported way to run the
application during that transition.

## PostgreSQL schema foundation

The relational domain models are in `models/relational.py`. When
`DATABASE_URL` is set, Flask initializes SQLAlchemy and exposes Flask-Migrate's
`db` commands. Configure a PostgreSQL URL in `backend\.env`, then, from the
`backend` directory, apply the checked-in initial migration with:

```powershell
flask --app app db upgrade
```

When changing SQLAlchemy models, generate and review a new migration before
applying it:

```powershell
flask --app app db migrate -m "Describe the schema change"
flask --app app db upgrade
```

The current migration foundation does not import MongoDB records.

## Prerequisites
- MongoDB installed and running (version 4.4 or higher)
- Python 3.8 or higher
- pymongo package installed

## Quick Setup

### 1. Install Dependencies
```bash
pip install pymongo
```

### 2. Initialize Database
```bash
cd backend
python init_database.py
```

This will:
- Create all required collections
- Set up indexes for optimal performance
- Create upload directory structure

### 3. Initialize with Sample Data (Optional)
```bash
python init_database.py --sample-data
```

This will also create:
- Sample departments (CSE, ECE, ME, CE, EE)
- Sample courses
- Test data for development

## Collections Structure

### Core Collections

#### users
Stores all user accounts (Manager, Admin, Teacher, Student, Librarian)
- **Indexes**: user_id (unique), email (unique), role, department, enrolled_courses
- **Key Fields**: user_id, email, password (hashed), role, full_name, department, enrolled_courses

#### courses
Course catalog and information
- **Indexes**: course_id (unique), course_name (text), department, semester
- **Key Fields**: course_id, course_name, department, semester, credits

#### attendance
Student attendance records
- **Indexes**: student_id, course_id, teacher_id, date, status
- **Compound Index**: (student_id, course_id, date, period) - unique
- **Key Fields**: student_id, course_id, teacher_id, date, period, status

#### marks
Student marks and assessment records
- **Indexes**: student_id, course_id, teacher_id, assessment, date
- **Key Fields**: student_id, course_id, teacher_id, assessment, marks_obtained, total_marks, percentage, grade

#### teacher_assignments
Maps teachers to their assigned courses
- **Indexes**: teacher_id, course_id
- **Compound Index**: (teacher_id, course_id) - unique
- **Key Fields**: teacher_id, course_id, assigned_at

### Resource Management

#### resources
File uploads (notes, assignments, etc.)
- **Indexes**: file_id (unique), uploaded_by, related_id, resource_type, is_active, uploaded_at
- **Key Fields**: file_id, unique_filename, original_filename, uploaded_by, resource_type, related_id

#### announcements
Course announcements
- **Indexes**: announcement_id (unique), course_id, created_by, created_at, is_active
- **Key Fields**: announcement_id, course_id, title, content, priority, created_by

### Communication

#### messages
Direct messages between users
- **Indexes**: sender_id, receiver_id, timestamp
- **Key Fields**: sender_id, receiver_id, message, timestamp

#### update_requests
Student profile update requests
- **Indexes**: student_id, teacher_id, status, requested_at
- **Key Fields**: student_id, teacher_id, updated_fields, status

### Library Management

#### books
Library book catalog
- **Indexes**: book_id (unique), isbn, title (text), author (text), category, is_active
- **Key Fields**: book_id, title, author, isbn, category, total_copies, available_copies

#### book_issues
Book issue/return records
- **Indexes**: book_id, student_id, status, issue_date, due_date
- **Key Fields**: book_id, student_id, issue_date, due_date, return_date, status

#### book_fines
Library fines
- **Indexes**: student_id, book_id, status, created_at
- **Key Fields**: student_id, book_id, amount, status, paid_at

### System Collections

#### logs
System activity logs
- **Indexes**: by (user), timestamp, action (text)
- **Key Fields**: action, by, timestamp

#### backups
System backup records
- **Indexes**: created_at
- **Key Fields**: created_at, data

#### departments
Department information
- **Indexes**: department_key (unique), department_name (text)
- **Key Fields**: department_key, department_name

## Manual Index Creation

If you need to create indexes manually:

```javascript
// Connect to MongoDB
use edunexus

// Users collection
db.users.createIndex({ "user_id": 1 }, { unique: true })
db.users.createIndex({ "email": 1 }, { unique: true })
db.users.createIndex({ "role": 1 })

// Attendance collection
db.attendance.createIndex({ "student_id": 1, "course_id": 1, "date": 1, "period": 1 }, { unique: true })
db.attendance.createIndex({ "date": 1 })

// Marks collection
db.marks.createIndex({ "student_id": 1, "course_id": 1 })
db.marks.createIndex({ "date": -1 })

// Resources collection
db.resources.createIndex({ "file_id": 1 }, { unique: true })
db.resources.createIndex({ "related_id": 1, "is_active": 1 })

// Books collection
db.books.createIndex({ "book_id": 1 }, { unique: true })
db.books.createIndex({ "title": "text", "author": "text" })
```

## Environment Variables

Set the following environment variables before running the initialization script:

```bash
# MongoDB Connection
export MONGO_URI="mongodb://localhost:27017/edunexus"

# For production
export MONGO_URI="mongodb://username:password@host:port/edunexus?authSource=admin"
```

## Upload Directory Structure

The initialization script creates the following directory structure:

```
backend/
├── uploads/
│   ├── resources/      # Course materials, notes
│   ├── profiles/       # Profile pictures
│   ├── documents/      # General documents
│   └── temp/           # Temporary uploads
```

Each directory contains a `.gitkeep` file to ensure it's tracked by Git.

## Verification

After initialization, verify the setup:

```bash
# Connect to MongoDB
mongosh

# Switch to database
use edunexus

# List collections
show collections

# Check indexes on a collection
db.users.getIndexes()

# Count documents
db.users.countDocuments()
```

## Performance Tips

1. **Index Usage**: The script creates indexes on frequently queried fields. Monitor query performance and add additional indexes as needed.

2. **Compound Indexes**: Compound indexes are created for queries that filter on multiple fields (e.g., student_id + course_id).

3. **Text Indexes**: Text indexes on title, author fields enable full-text search capabilities.

4. **Date Indexes**: Descending indexes on timestamp/date fields optimize recent data queries.

## Backup and Restore

### Backup
```bash
mongodump --db edunexus --out backup/

# With authentication
mongodump --uri="mongodb://username:password@host:port/edunexus" --out backup/
```

### Restore
```bash
mongorestore --db edunexus backup/edunexus/

# With authentication
mongorestore --uri="mongodb://username:password@host:port/edunexus" backup/edunexus/
```

## Troubleshooting

### Connection Issues
- Ensure MongoDB is running: `sudo systemctl status mongod`
- Check port: `netstat -an | grep 27017`
- Verify connection string format

### Index Creation Errors
- "Index already exists" - This is normal if re-running the script
- "Duplicate key error" - Clear existing data or drop the index first

### Permission Issues
- Ensure the MongoDB user has appropriate permissions
- Check file system permissions for upload directories

## Migration from Existing Database

If you have an existing database and want to add indexes:

```bash
python init_database.py
```

The script will skip existing collections and only create missing indexes.

## Development vs Production

### Development
- Use default MongoDB URI (localhost)
- Enable sample data creation
- Use MongoDB without authentication

### Production
- Use secure MongoDB URI with authentication
- Set up replica sets for high availability
- Enable MongoDB authentication and SSL/TLS
- Regular backups via cron job
- Monitor index usage and query performance

## Additional Resources

- [MongoDB Documentation](https://docs.mongodb.com/)
- [PyMongo Documentation](https://pymongo.readthedocs.io/)
- [MongoDB Index Optimization](https://docs.mongodb.com/manual/indexes/)

## Support

For issues or questions:
1. Check MongoDB logs: `/var/log/mongodb/mongod.log`
2. Verify database connection in application logs
3. Review this documentation
4. Check MongoDB Atlas documentation if using cloud hosting
