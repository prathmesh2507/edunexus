# Database Setup Guide

## Migration status

MongoDB remains the default and production fallback. Set
`DATABASE_BACKEND=postgres` only for isolated migration testing; this
enables relational authentication, initialization, settings, PostgreSQL backup
operations, and the migrated manager, admin, teacher, student, and librarian
workflows listed below. Manager reports/restore and some manager operations,
admin reports, the teacher dashboard's legacy pending-request count, and
MongoDB data import remain incomplete. Student profile, enrollment, attendance, marks,
requests, messaging, resources, reports, and profile-picture updates now have
PostgreSQL paths. Librarian catalog, checkout/return, fines, dashboard, and
reports now have PostgreSQL paths. Do not route production traffic to
PostgreSQL or remove MongoDB until all APIs and existing data have been
migrated and verified against a real PostgreSQL server.

The repository scan found 20 Python files that still have MongoDB references
(14 were expected in the original migration request):

| File | Current MongoDB behavior | Required relational replacement and response/dependency |
|---|---|---|
| `app.py` | Mongo connection and scheduled backup settings/data | SQLAlchemy startup and persisted backup settings; keep existing app factory and JSON/static responses |
| `config.py` | MongoDB is still the default backend and is required by production configuration | Keep the explicit Mongo fallback until migration acceptance; update startup requirements only after all production routes are relational |
| `settings/settings.py` | Exposes the MongoDB URI for legacy configuration | Retain only for the Mongo fallback; PostgreSQL settings must use the shared SQLAlchemy configuration |
| `database/connection.py` | Exposes a `PyMongo` connection initializer | Replace callers with the shared SQLAlchemy `db` extension; no API response |
| `extensions.py` | Creates the shared PyMongo extension | Retain only during fallback; SQLAlchemy/Migrate are already registered alongside it |
| `init_database.py` | Creates collections/indexes and optional Mongo sample data | `--postgres` verifies PostgreSQL, runs Alembic and idempotent platform seeds; legacy default remains MongoDB |
| `middleware/auth_middleware.py` | Checks Mongo sessions and JWT role claims | Relational active-session/user lookup when PostgreSQL auth is explicitly enabled; preserves 401/403 contract and Mongo fallback |
| `models/manager_models.py` | Department/year-semester document queries and admin assignment | `Department`, `OrganizationalUnit`, `AcademicPeriod`, and `User` SQL operations; preserve manager JSON responses |
| `models/department_model.py` | Department statistics, hierarchy, deletion safety, search, active lists, and status updates | `OrganizationalUnit`, `AcademicPeriod`, `Course`, and tenant-scoped `User` queries; preserve statistics/hierarchy structures |
| `models/library_model.py` | Mongo-only book statistics/search, issue history, eligibility, popular/overdue reports used by the fallback | Replace with SQLAlchemy helpers if shared outside Mongo routes; migrated librarian endpoints currently use tenant-scoped `LibraryBook`, `LibraryLoan`, `LibraryFine`, and `User` queries |
| `models/attendance_model.py` | Contains a Mongo-specific date-range filter helper; the other validation/summary helpers are database-agnostic | Replace the query-filter helper with SQLAlchemy date predicates at migrated call sites; preserve generic validation and attendance summary behavior |
| `models/user_model.py` | Reads/writes Mongo user documents | `User` SQLAlchemy CRUD; preserve user serialization and existing auth response fields |
| `utils/helper.py` | Mongo `ObjectId` validity/conversion helpers (alongside generic utilities) | UUID-aware serialization/validation where callers move to SQL; utility response shapes stay unchanged |
| `routes/auth_routes.py` | Mongo user, session, and refresh-token queries | PostgreSQL opt-in now covers register/login/profile/password/logout/refresh; JSON token/user response contract retained |
| `routes/manager_routes.py` | Several PostgreSQL branches now cover department and academic-period CRUD, admin management/assignment, scoped user/dashboard/analytics/log endpoints, backup history/configuration, and schedules; remaining reports, backup exports, and restore paths still need migration and testing | `OrganizationalUnit`, `AcademicPeriod`, `User`, `AuditEvent`, `BackupRecord`, and settings; preserve JSON, download, and report responses |
| `routes/admin_routes.py` | PostgreSQL branches cover department dashboard, academic periods, course CRUD/list, teacher assignment/create/list/update/status/password, student create/list/update/status/password/deactivation, profile-request approval/rejection, and admin messaging. Remaining reports and promotion workflows still need migration/testing. | `Course`, `AcademicPeriod`, `OrganizationalUnit`, `TeacherAssignment`, `Enrollment`, `User`, `ProfileUpdateRequest`, `DirectMessage`, and `AuditEvent`; preserve current JSON/file responses |
| `routes/teacher_routes.py` | PostgreSQL branches cover dashboard, attendance and marks CRUD/history including bulk upload, course/student listings, announcements, messaging, performance, analytics, PDF export, and resource upload/list/download/delete. The legacy teacher-owned pending-request count has no matching relational model. | `AttendanceRecord`, `Assessment`, `Mark`, `TeacherAssignment`, `Enrollment`, `Course`, `Announcement`, `DirectMessage`, and `LearningResource`; preserve JSON, file download, and report contracts |
| `routes/student_routes.py` | PostgreSQL branches cover profile, enrollment, attendance, marks, profile update requests, messaging, resources, announcements, reports, analytics, and profile-picture updates. | `User`, `Enrollment`, `AttendanceRecord`, `Mark`, `ProfileUpdateRequest`, `DirectMessage`, `LearningResource`, and `Announcement`; preserve JSON/file responses |
| `routes/librarian_routes.py` | PostgreSQL branches cover books, loans/issues, fines, search, student lookup, dashboard, analytics, and reports. Catalog/payment metadata is stored in relational JSON fields. | `LibraryBook`, `LibraryLoan`, `LibraryFine`, and tenant-scoped `User`; preserve JSON/report responses and transactional inventory counts |
| `routes/settings_routes.py` | Branding reads/writes and Mongo logs | PostgreSQL opt-in now stores branding in `SystemSetting` and writes `AuditEvent`; preserves settings JSON responses and existing file upload URLs |

These are real runtime dependencies, not historical migration scripts or
documentation. The migration is incomplete; the inventory does not imply
those route groups have been converted.

The latest live PostgreSQL verification applied migrations through
`c2f71d9a4e10`; `flask db check` reported no model drift. The relational unit
suite passed 20 tests. Seven live PostgreSQL integration tests ran: six passed
and the isolated restore test was skipped because the configured PostgreSQL
role does not have `CREATEDB`. Authentication and manager, admin, teacher,
student, librarian, and backup workflows are covered. Restore into a separate
staging database, migration of existing MongoDB data, and the remaining
endpoints listed above are still unverified; do not treat PostgreSQL migration
acceptance or production cutover as complete.

## PostgreSQL setup and opt-in

The relational domain models are in `models/relational.py`. Configure an
isolated development database URL and explicitly opt in from PowerShell:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://user:password@localhost:5432/edunexus_dev"
$env:DATABASE_BACKEND = "postgres"
```

From `backend`, initialize without deleting or recreating existing tables:

```powershell
python init_database.py --postgres
```

That command checks PostgreSQL connectivity, applies Alembic revisions, and
adds only missing system roles, permissions, and the starter plan. To run
migrations directly:

```powershell
flask --app app db upgrade
```

When changing SQLAlchemy models, generate and review a new migration before
applying it:

```powershell
flask --app app db migrate -m "Describe the schema change"
flask --app app db upgrade
```

`DATABASE_URL` alone does not change application routing. The checked-in
migrations create schema only; they do not import MongoDB records. A real
PostgreSQL server is required for acceptance testing. SQLite tests are unit
tests only and must not be reported as PostgreSQL integration results.

PostgreSQL backups require `pg_dump` and `pg_restore` on `PATH` (or
`POSTGRES_TOOLS_DIRECTORY`). Successful backups are custom-format dumps whose
generated files are validated with `pg_restore --list` before being recorded
as completed. Configure `POSTGRES_BACKUP_DIRECTORY` to change the default
`backend/instance/backups` location. To test restoration, configure
`DATABASE_RESTORE_URL` to a separate staging database; the restore endpoint
refuses the active application database and requires an `.dump` upload plus
the existing confirmation phrase. Never point it at production.

The existing manager backup UI discovers the configured backend. PostgreSQL
offers the restorable dump format; the MongoDB fallback retains JSON/PDF/Excel/
Word exports. `GET /manager/backup/history` returns the latest 100 PostgreSQL
backup/restore records.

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
