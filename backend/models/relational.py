import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)

from extensions import db


class TimestampMixin:
    created_at = db.Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = db.Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class Organization(TimestampMixin, db.Model):
    __tablename__ = "organizations"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = db.Column(String(200), nullable=False)
    slug = db.Column(String(100), nullable=False, unique=True)
    institution_type = db.Column(String(80), nullable=False)
    status = db.Column(String(24), nullable=False, default="pending")
    contact_email = db.Column(String(320))
    contact_phone = db.Column(String(40))
    address = db.Column(Text)
    branding = db.Column(JSON, nullable=False, default=dict)
    academic_terminology = db.Column(JSON, nullable=False, default=dict)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'active', 'suspended', 'inactive')",
            name="ck_organizations_status",
        ),
    )


class SubscriptionPlan(TimestampMixin, db.Model):
    __tablename__ = "subscription_plans"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code = db.Column(String(40), nullable=False, unique=True)
    name = db.Column(String(100), nullable=False)
    description = db.Column(Text)
    limits = db.Column(JSON, nullable=False, default=dict)
    entitlements = db.Column(JSON, nullable=False, default=dict)
    is_active = db.Column(Boolean, nullable=False, default=True)


class OrganizationSubscription(TimestampMixin, db.Model):
    __tablename__ = "organization_subscriptions"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    plan_id = db.Column(
        Uuid(as_uuid=True), ForeignKey("subscription_plans.id", ondelete="RESTRICT"), nullable=False
    )
    status = db.Column(String(24), nullable=False, default="trial")
    starts_at = db.Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    renews_at = db.Column(DateTime(timezone=True))
    ended_at = db.Column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(
            "status IN ('trial', 'active', 'past_due', 'cancelled', 'expired')",
            name="ck_organization_subscriptions_status",
        ),
        Index("ix_organization_subscriptions_org_status", "organization_id", "status"),
    )


class User(TimestampMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT")
    )
    public_id = db.Column(String(80))
    full_name = db.Column(String(200), nullable=False)
    email = db.Column(String(320), nullable=False)
    username = db.Column(String(120))
    password_hash = db.Column(String(255), nullable=False)
    role = db.Column(String(40), nullable=False)
    department_id = db.Column(Uuid(as_uuid=True))
    is_active = db.Column(Boolean, nullable=False, default=True)
    is_platform_admin = db.Column(Boolean, nullable=False, default=False)
    profile = db.Column(JSON, nullable=False, default=dict)
    mfa_secret_encrypted = db.Column(Text)
    pending_mfa_secret_encrypted = db.Column(Text)
    mfa_enabled = db.Column(Boolean, nullable=False, default=False)
    recovery_code_hashes = db.Column(JSON, nullable=False, default=list)
    failed_login_count = db.Column(Integer, nullable=False, default=0)
    locked_until = db.Column(DateTime(timezone=True))
    email_verified_at = db.Column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_users_org_id"),
        UniqueConstraint("organization_id", "email", name="uq_users_org_email"),
        UniqueConstraint("organization_id", "public_id", name="uq_users_org_public_id"),
        ForeignKeyConstraint(
            ["organization_id", "department_id"],
            ["organizational_units.organization_id", "organizational_units.id"],
            ondelete="RESTRICT",
            name="fk_users_org_department",
        ),
        Index(
            "uq_users_platform_email",
            "email",
            unique=True,
            postgresql_where=text("organization_id IS NULL"),
            sqlite_where=text("organization_id IS NULL"),
        ),
        Index("ix_users_org_role_active", "organization_id", "role", "is_active"),
    )


class Role(TimestampMixin, db.Model):
    __tablename__ = "roles"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT")
    )
    code = db.Column(String(80), nullable=False)
    name = db.Column(String(120), nullable=False)
    description = db.Column(Text)
    is_system = db.Column(Boolean, nullable=False, default=False)

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_roles_org_id"),
        UniqueConstraint("organization_id", "code", name="uq_roles_org_code"),
        Index(
            "uq_roles_global_code",
            "code",
            unique=True,
            postgresql_where=text("organization_id IS NULL"),
            sqlite_where=text("organization_id IS NULL"),
        ),
    )


class Permission(db.Model):
    __tablename__ = "permissions"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code = db.Column(String(120), nullable=False, unique=True)
    description = db.Column(Text)
    scope_type = db.Column(String(40), nullable=False, default="organization")


class RolePermission(db.Model):
    __tablename__ = "role_permissions"

    role_id = db.Column(
        Uuid(as_uuid=True), ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True
    )
    permission_id = db.Column(
        Uuid(as_uuid=True), ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True
    )


class UserRole(TimestampMixin, db.Model):
    __tablename__ = "user_roles"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(Uuid(as_uuid=True), nullable=False)
    user_id = db.Column(Uuid(as_uuid=True), nullable=False)
    role_id = db.Column(Uuid(as_uuid=True), nullable=False)
    scope_type = db.Column(String(40), nullable=False, default="organization")
    scope_id = db.Column(Uuid(as_uuid=True))

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["users.organization_id", "users.id"],
            ondelete="CASCADE",
            name="fk_user_roles_org_user",
        ),
        ForeignKeyConstraint(
            ["organization_id", "role_id"],
            ["roles.organization_id", "roles.id"],
            ondelete="CASCADE",
            name="fk_user_roles_org_role",
        ),
        UniqueConstraint(
            "organization_id",
            "user_id",
            "role_id",
            "scope_type",
            "scope_id",
            name="uq_user_roles_scope",
        ),
    )


class OrganizationalUnit(TimestampMixin, db.Model):
    __tablename__ = "organizational_units"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    parent_id = db.Column(Uuid(as_uuid=True))
    unit_type = db.Column(String(40), nullable=False)
    name = db.Column(String(160), nullable=False)
    code = db.Column(String(80))
    settings = db.Column(JSON, nullable=False, default=dict)
    is_active = db.Column(Boolean, nullable=False, default=True)

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_organizational_units_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "parent_id"],
            ["organizational_units.organization_id", "organizational_units.id"],
            ondelete="RESTRICT",
            name="fk_organizational_units_parent",
        ),
        UniqueConstraint("organization_id", "unit_type", "code", name="uq_organizational_units_code"),
        Index("ix_organizational_units_org_type", "organization_id", "unit_type"),
    )


class AcademicPeriod(TimestampMixin, db.Model):
    __tablename__ = "academic_periods"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    department_id = db.Column(Uuid(as_uuid=True))
    name = db.Column(String(120), nullable=False)
    period_type = db.Column(String(40), nullable=False)
    configuration = db.Column(JSON, nullable=False, default=dict)
    starts_on = db.Column(Date)
    ends_on = db.Column(Date)
    status = db.Column(String(24), nullable=False, default="planned")

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_academic_periods_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "department_id"],
            ["organizational_units.organization_id", "organizational_units.id"],
            ondelete="RESTRICT",
            name="fk_academic_periods_org_department",
        ),
        UniqueConstraint("organization_id", "period_type", "name", name="uq_academic_periods_name"),
        CheckConstraint(
            "status IN ('planned', 'active', 'completed', 'archived')",
            name="ck_academic_periods_status",
        ),
    )


class Course(TimestampMixin, db.Model):
    __tablename__ = "courses"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    department_id = db.Column(Uuid(as_uuid=True), nullable=False)
    academic_period_id = db.Column(Uuid(as_uuid=True), nullable=False)
    code = db.Column(String(80), nullable=False)
    name = db.Column(String(200), nullable=False)
    description = db.Column(Text)
    credits = db.Column(Numeric(5, 2))
    is_active = db.Column(Boolean, nullable=False, default=True)

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_courses_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "department_id"],
            ["organizational_units.organization_id", "organizational_units.id"],
            ondelete="RESTRICT",
            name="fk_courses_org_department",
        ),
        ForeignKeyConstraint(
            ["organization_id", "academic_period_id"],
            ["academic_periods.organization_id", "academic_periods.id"],
            ondelete="RESTRICT",
            name="fk_courses_org_period",
        ),
        UniqueConstraint("organization_id", "code", "academic_period_id", name="uq_courses_code_period"),
        Index("ix_courses_org_department_period", "organization_id", "department_id", "academic_period_id"),
    )


class Enrollment(TimestampMixin, db.Model):
    __tablename__ = "enrollments"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(Uuid(as_uuid=True), nullable=False)
    student_id = db.Column(Uuid(as_uuid=True), nullable=False)
    course_id = db.Column(Uuid(as_uuid=True), nullable=False)
    status = db.Column(String(24), nullable=False, default="active")

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "student_id"],
            ["users.organization_id", "users.id"],
            ondelete="CASCADE",
            name="fk_enrollments_org_student",
        ),
        ForeignKeyConstraint(
            ["organization_id", "course_id"],
            ["courses.organization_id", "courses.id"],
            ondelete="CASCADE",
            name="fk_enrollments_org_course",
        ),
        UniqueConstraint("organization_id", "student_id", "course_id", name="uq_enrollments_student_course"),
        Index("ix_enrollments_org_course_status", "organization_id", "course_id", "status"),
    )


class TeacherAssignment(TimestampMixin, db.Model):
    __tablename__ = "teacher_assignments"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(Uuid(as_uuid=True), nullable=False)
    teacher_id = db.Column(Uuid(as_uuid=True), nullable=False)
    course_id = db.Column(Uuid(as_uuid=True), nullable=False)
    assigned_by_id = db.Column(Uuid(as_uuid=True))

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "teacher_id"],
            ["users.organization_id", "users.id"],
            ondelete="CASCADE",
            name="fk_teacher_assignments_org_teacher",
        ),
        ForeignKeyConstraint(
            ["organization_id", "course_id"],
            ["courses.organization_id", "courses.id"],
            ondelete="CASCADE",
            name="fk_teacher_assignments_org_course",
        ),
        ForeignKeyConstraint(
            ["organization_id", "assigned_by_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_teacher_assignments_org_assigner",
        ),
        UniqueConstraint("organization_id", "teacher_id", "course_id", name="uq_teacher_assignments_pair"),
    )


class AttendanceRecord(TimestampMixin, db.Model):
    __tablename__ = "attendance_records"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(Uuid(as_uuid=True), nullable=False)
    student_id = db.Column(Uuid(as_uuid=True), nullable=False)
    course_id = db.Column(Uuid(as_uuid=True), nullable=False)
    teacher_id = db.Column(Uuid(as_uuid=True), nullable=False)
    attended_on = db.Column(Date, nullable=False)
    period = db.Column(String(40), nullable=False, default="")
    status = db.Column(String(24), nullable=False)
    notes = db.Column(Text)

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "student_id"],
            ["users.organization_id", "users.id"],
            ondelete="CASCADE",
            name="fk_attendance_org_student",
        ),
        ForeignKeyConstraint(
            ["organization_id", "course_id"],
            ["courses.organization_id", "courses.id"],
            ondelete="CASCADE",
            name="fk_attendance_org_course",
        ),
        ForeignKeyConstraint(
            ["organization_id", "teacher_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_attendance_org_teacher",
        ),
        UniqueConstraint(
            "organization_id", "student_id", "course_id", "attended_on", "period",
            name="uq_attendance_student_course_session",
        ),
        CheckConstraint("status IN ('present', 'absent', 'late', 'excused')", name="ck_attendance_status"),
        Index("ix_attendance_org_course_date", "organization_id", "course_id", "attended_on"),
    )


class Assessment(TimestampMixin, db.Model):
    __tablename__ = "assessments"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(Uuid(as_uuid=True), nullable=False)
    course_id = db.Column(Uuid(as_uuid=True), nullable=False)
    created_by_id = db.Column(Uuid(as_uuid=True), nullable=False)
    name = db.Column(String(160), nullable=False)
    assessment_type = db.Column(String(60), nullable=False)
    total_marks = db.Column(Numeric(8, 2), nullable=False)
    due_on = db.Column(Date)
    published_at = db.Column(DateTime(timezone=True))
    scheduled_at = db.Column(DateTime(timezone=True))
    duration_minutes = db.Column(Integer)
    instructions = db.Column(Text)
    status = db.Column(String(24), nullable=False, default="draft")

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "course_id"],
            ["courses.organization_id", "courses.id"],
            ondelete="CASCADE",
            name="fk_assessments_org_course",
        ),
        ForeignKeyConstraint(
            ["organization_id", "created_by_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_assessments_org_creator",
        ),
        CheckConstraint("total_marks > 0", name="ck_assessments_total_marks"),
        UniqueConstraint("organization_id", "id", name="uq_assessments_org_id"),
        UniqueConstraint("organization_id", "course_id", "name", name="uq_assessments_course_name"),
    )


class Mark(TimestampMixin, db.Model):
    __tablename__ = "marks"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(Uuid(as_uuid=True), nullable=False)
    assessment_id = db.Column(Uuid(as_uuid=True), nullable=False)
    student_id = db.Column(Uuid(as_uuid=True), nullable=False)
    marks_obtained = db.Column(Numeric(8, 2), nullable=False)
    feedback = db.Column(Text)

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "assessment_id"],
            ["assessments.organization_id", "assessments.id"],
            ondelete="CASCADE",
            name="fk_marks_org_assessment",
        ),
        ForeignKeyConstraint(
            ["organization_id", "student_id"],
            ["users.organization_id", "users.id"],
            ondelete="CASCADE",
            name="fk_marks_org_student",
        ),
        UniqueConstraint("organization_id", "assessment_id", "student_id", name="uq_marks_assessment_student"),
        CheckConstraint("marks_obtained >= 0", name="ck_marks_nonnegative"),
    )


class LearningResource(TimestampMixin, db.Model):
    __tablename__ = "learning_resources"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(Uuid(as_uuid=True), nullable=False)
    course_id = db.Column(Uuid(as_uuid=True), nullable=False)
    uploaded_by_id = db.Column(Uuid(as_uuid=True), nullable=False)
    title = db.Column(String(200), nullable=False)
    resource_type = db.Column(String(40), nullable=False)
    storage_key = db.Column(String(500))
    external_url = db.Column(String(2000))
    metadata_json = db.Column(JSON, nullable=False, default=dict)
    is_active = db.Column(Boolean, nullable=False, default=True)

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "course_id"],
            ["courses.organization_id", "courses.id"],
            ondelete="CASCADE",
            name="fk_resources_org_course",
        ),
        ForeignKeyConstraint(
            ["organization_id", "uploaded_by_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_resources_org_uploader",
        ),
        Index("ix_resources_org_course_active", "organization_id", "course_id", "is_active"),
    )


class Announcement(TimestampMixin, db.Model):
    __tablename__ = "announcements"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(Uuid(as_uuid=True), nullable=False)
    course_id = db.Column(Uuid(as_uuid=True))
    created_by_id = db.Column(Uuid(as_uuid=True), nullable=False)
    title = db.Column(String(200), nullable=False)
    content = db.Column(Text, nullable=False)
    priority = db.Column(String(24), nullable=False, default="normal")
    is_active = db.Column(Boolean, nullable=False, default=True)
    published_at = db.Column(DateTime(timezone=True))

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "course_id"],
            ["courses.organization_id", "courses.id"],
            ondelete="CASCADE",
            name="fk_announcements_org_course",
        ),
        ForeignKeyConstraint(
            ["organization_id", "created_by_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_announcements_org_creator",
        ),
        Index("ix_announcements_org_published", "organization_id", "published_at"),
    )


class DirectMessage(TimestampMixin, db.Model):
    __tablename__ = "direct_messages"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(Uuid(as_uuid=True), nullable=False)
    sender_id = db.Column(Uuid(as_uuid=True), nullable=False)
    receiver_id = db.Column(Uuid(as_uuid=True), nullable=False)
    subject = db.Column(String(200))
    content = db.Column(Text, nullable=False)
    read_at = db.Column(DateTime(timezone=True))

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "sender_id"],
            ["users.organization_id", "users.id"],
            ondelete="CASCADE",
            name="fk_messages_org_sender",
        ),
        ForeignKeyConstraint(
            ["organization_id", "receiver_id"],
            ["users.organization_id", "users.id"],
            ondelete="CASCADE",
            name="fk_messages_org_receiver",
        ),
        Index("ix_messages_org_receiver_created", "organization_id", "receiver_id", "created_at"),
    )


class LibraryBook(TimestampMixin, db.Model):
    __tablename__ = "library_books"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    book_code = db.Column(String(80), nullable=False)
    isbn = db.Column(String(32))
    title = db.Column(String(240), nullable=False)
    author = db.Column(String(200))
    category = db.Column(String(120))
    total_copies = db.Column(Integer, nullable=False, default=1)
    available_copies = db.Column(Integer, nullable=False, default=1)
    is_active = db.Column(Boolean, nullable=False, default=True)
    details = db.Column(JSON, nullable=False, default=dict)

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_library_books_org_id"),
        UniqueConstraint("organization_id", "book_code", name="uq_library_books_code"),
        CheckConstraint("total_copies >= 0", name="ck_library_books_total_copies"),
        CheckConstraint("available_copies >= 0 AND available_copies <= total_copies", name="ck_library_books_available"),
        Index("ix_library_books_org_title", "organization_id", "title"),
    )


class LibraryLoan(TimestampMixin, db.Model):
    __tablename__ = "library_loans"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(Uuid(as_uuid=True), nullable=False)
    book_id = db.Column(Uuid(as_uuid=True), nullable=False)
    student_id = db.Column(Uuid(as_uuid=True), nullable=False)
    issued_by_id = db.Column(Uuid(as_uuid=True), nullable=False)
    issued_on = db.Column(Date, nullable=False)
    due_on = db.Column(Date, nullable=False)
    returned_on = db.Column(Date)
    status = db.Column(String(24), nullable=False, default="issued")

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_library_loans_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "book_id"],
            ["library_books.organization_id", "library_books.id"],
            ondelete="RESTRICT",
            name="fk_library_loans_org_book",
        ),
        ForeignKeyConstraint(
            ["organization_id", "student_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_library_loans_org_student",
        ),
        ForeignKeyConstraint(
            ["organization_id", "issued_by_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_library_loans_org_issuer",
        ),
        CheckConstraint("status IN ('issued', 'returned', 'lost')", name="ck_library_loans_status"),
        Index("ix_library_loans_org_student_status", "organization_id", "student_id", "status"),
    )


class LibraryFine(TimestampMixin, db.Model):
    __tablename__ = "library_fines"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(Uuid(as_uuid=True), nullable=False)
    loan_id = db.Column(Uuid(as_uuid=True), nullable=False)
    student_id = db.Column(Uuid(as_uuid=True), nullable=False)
    amount = db.Column(Numeric(10, 2), nullable=False)
    status = db.Column(String(24), nullable=False, default="unpaid")
    paid_at = db.Column(DateTime(timezone=True))
    payment_reference = db.Column(String(160))
    details = db.Column(JSON, nullable=False, default=dict)

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "loan_id"],
            ["library_loans.organization_id", "library_loans.id"],
            ondelete="RESTRICT",
            name="fk_library_fines_org_loan",
        ),
        ForeignKeyConstraint(
            ["organization_id", "student_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_library_fines_org_student",
        ),
        CheckConstraint("amount >= 0", name="ck_library_fines_amount"),
        CheckConstraint("status IN ('unpaid', 'paid', 'waived')", name="ck_library_fines_status"),
    )


class FeeStructure(TimestampMixin, db.Model):
    __tablename__ = "fee_structures"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    academic_period_id = db.Column(Uuid(as_uuid=True))
    name = db.Column(String(160), nullable=False)
    amount = db.Column(Numeric(12, 2), nullable=False)
    due_on = db.Column(Date)
    is_active = db.Column(Boolean, nullable=False, default=True)

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_fee_structures_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "academic_period_id"],
            ["academic_periods.organization_id", "academic_periods.id"],
            ondelete="RESTRICT",
            name="fk_fee_structures_org_period",
        ),
        CheckConstraint("amount >= 0", name="ck_fee_structures_amount"),
        Index("ix_fee_structures_org_active", "organization_id", "is_active"),
    )


class StudentFeeAssignment(TimestampMixin, db.Model):
    __tablename__ = "student_fee_assignments"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(Uuid(as_uuid=True), nullable=False)
    student_id = db.Column(Uuid(as_uuid=True), nullable=False)
    fee_structure_id = db.Column(Uuid(as_uuid=True), nullable=False)
    concession_amount = db.Column(Numeric(12, 2), nullable=False, default=0)
    status = db.Column(String(24), nullable=False, default="pending")

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_student_fee_assignments_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "student_id"],
            ["users.organization_id", "users.id"],
            ondelete="CASCADE",
            name="fk_student_fees_org_student",
        ),
        ForeignKeyConstraint(
            ["organization_id", "fee_structure_id"],
            ["fee_structures.organization_id", "fee_structures.id"],
            ondelete="RESTRICT",
            name="fk_student_fees_org_structure",
        ),
        UniqueConstraint(
            "organization_id",
            "student_id",
            "fee_structure_id",
            name="uq_student_fee_assignment",
        ),
        CheckConstraint("concession_amount >= 0", name="ck_student_fee_concession"),
        CheckConstraint(
            "status IN ('pending', 'partial', 'paid', 'waived')",
            name="ck_student_fee_status",
        ),
        Index(
            "ix_student_fees_org_student_status",
            "organization_id",
            "student_id",
            "status",
        ),
    )


class FeePayment(TimestampMixin, db.Model):
    __tablename__ = "fee_payments"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(Uuid(as_uuid=True), nullable=False)
    assignment_id = db.Column(Uuid(as_uuid=True), nullable=False)
    student_id = db.Column(Uuid(as_uuid=True), nullable=False)
    recorded_by_id = db.Column(Uuid(as_uuid=True), nullable=False)
    amount = db.Column(Numeric(12, 2), nullable=False)
    method = db.Column(String(40), nullable=False)
    reference = db.Column(String(160))
    idempotency_key = db.Column(String(160))
    received_at = db.Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "assignment_id"],
            ["student_fee_assignments.organization_id", "student_fee_assignments.id"],
            ondelete="RESTRICT",
            name="fk_fee_payments_org_assignment",
        ),
        ForeignKeyConstraint(
            ["organization_id", "student_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_fee_payments_org_student",
        ),
        ForeignKeyConstraint(
            ["organization_id", "recorded_by_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_fee_payments_org_recorder",
        ),
        CheckConstraint("amount > 0", name="ck_fee_payments_amount"),
        CheckConstraint(
            "method IN ('cash', 'bank_transfer', 'cheque', 'manual_online')",
            name="ck_fee_payments_method",
        ),
        Index("ix_fee_payments_org_student", "organization_id", "student_id"),
        Index(
            "uq_fee_payments_org_reference",
            "organization_id",
            "reference",
            unique=True,
            postgresql_where=text("reference IS NOT NULL"),
            sqlite_where=text("reference IS NOT NULL"),
        ),
        Index(
            "uq_fee_payments_org_idempotency",
            "organization_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
    )


class FeeInstallment(TimestampMixin, db.Model):
    __tablename__ = "fee_installments"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(Uuid(as_uuid=True), nullable=False)
    assignment_id = db.Column(Uuid(as_uuid=True), nullable=False)
    name = db.Column(String(160), nullable=False)
    amount = db.Column(Numeric(12, 2), nullable=False)
    due_on = db.Column(Date)
    status = db.Column(String(24), nullable=False, default="pending")

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_fee_installments_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "assignment_id"],
            ["student_fee_assignments.organization_id", "student_fee_assignments.id"],
            ondelete="CASCADE",
            name="fk_fee_installments_org_assignment",
        ),
        CheckConstraint("amount > 0", name="ck_fee_installments_amount"),
        CheckConstraint(
            "status IN ('pending', 'partial', 'paid', 'waived')",
            name="ck_fee_installments_status",
        ),
        Index("ix_fee_installments_org_assignment", "organization_id", "assignment_id"),
    )


class ScholarshipConcession(TimestampMixin, db.Model):
    __tablename__ = "scholarship_concessions"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(Uuid(as_uuid=True), nullable=False)
    assignment_id = db.Column(Uuid(as_uuid=True), nullable=False)
    student_id = db.Column(Uuid(as_uuid=True), nullable=False)
    amount = db.Column(Numeric(12, 2), nullable=False)
    reason = db.Column(String(500), nullable=False)
    is_active = db.Column(Boolean, nullable=False, default=True)
    approved_by_id = db.Column(Uuid(as_uuid=True), nullable=False)

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_scholarship_concessions_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "assignment_id"],
            ["student_fee_assignments.organization_id", "student_fee_assignments.id"],
            ondelete="CASCADE",
            name="fk_scholarship_concessions_org_assignment",
        ),
        ForeignKeyConstraint(
            ["organization_id", "student_id"],
            ["users.organization_id", "users.id"],
            ondelete="CASCADE",
            name="fk_scholarship_concessions_org_student",
        ),
        ForeignKeyConstraint(
            ["organization_id", "approved_by_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_scholarship_concessions_org_approver",
        ),
        CheckConstraint("amount >= 0", name="ck_scholarship_concessions_amount"),
        Index("ix_scholarship_concessions_org_assignment", "organization_id", "assignment_id"),
    )


class Notification(TimestampMixin, db.Model):
    __tablename__ = "notifications"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(Uuid(as_uuid=True), nullable=False)
    user_id = db.Column(Uuid(as_uuid=True), nullable=False)
    notification_type = db.Column(String(60), nullable=False)
    title = db.Column(String(200), nullable=False)
    body = db.Column(Text, nullable=False)
    resource_type = db.Column(String(60))
    resource_id = db.Column(Uuid(as_uuid=True))
    read_at = db.Column(DateTime(timezone=True))

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["users.organization_id", "users.id"],
            ondelete="CASCADE",
            name="fk_notifications_org_user",
        ),
        Index("ix_notifications_org_user_read", "organization_id", "user_id", "read_at"),
    )


class AuditEvent(db.Model):
    __tablename__ = "audit_events"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT")
    )
    actor_id = db.Column(Uuid(as_uuid=True))
    action = db.Column(String(120), nullable=False)
    outcome = db.Column(String(24), nullable=False)
    resource_type = db.Column(String(80))
    resource_id = db.Column(String(120))
    event_details = db.Column(JSON, nullable=False, default=dict)
    occurred_at = db.Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "actor_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_audit_events_org_actor",
        ),
        Index("ix_audit_events_org_time", "organization_id", "occurred_at"),
        Index("ix_audit_events_actor_time", "actor_id", "occurred_at"),
    )


class Session(db.Model):
    __tablename__ = "sessions"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = db.Column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    jti = db.Column(String(120), nullable=False, unique=True)
    token_type = db.Column(String(24), nullable=False)
    revoked = db.Column(Boolean, nullable=False, default=False)
    expires_at = db.Column(DateTime(timezone=True), nullable=False)
    created_at = db.Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ix_sessions_user_active", "user_id", "revoked", "expires_at"),
        Index("ix_sessions_jti", "jti"),
    )


class RefreshToken(db.Model):
    __tablename__ = "refresh_tokens"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = db.Column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash = db.Column(String(255), nullable=False, unique=True)
    revoked = db.Column(Boolean, nullable=False, default=False)
    expires_at = db.Column(DateTime(timezone=True), nullable=False)
    created_at = db.Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ix_refresh_tokens_user_active", "user_id", "revoked", "expires_at"),
    )


class PasswordResetToken(db.Model):
    __tablename__ = "password_reset_tokens"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = db.Column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash = db.Column(String(255), nullable=False, unique=True)
    purpose = db.Column(String(32), nullable=False, default="password_reset")
    used = db.Column(Boolean, nullable=False, default=False)
    expires_at = db.Column(DateTime(timezone=True), nullable=False)
    created_at = db.Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        Index(
            "ix_account_action_tokens_user_purpose_used_expiry",
            "user_id",
            "purpose",
            "used",
            "expires_at",
        ),
    )


class ManagerInvitationAcceptance(db.Model):
    __tablename__ = "manager_invitation_acceptances"

    invitation_id = db.Column(String(80), primary_key=True)
    institution_id = db.Column(String(120), nullable=False)
    organization_id = db.Column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    manager_user_id = db.Column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    invited_email = db.Column(String(320), nullable=False)
    expires_at = db.Column(DateTime(timezone=True), nullable=False)
    accepted_at = db.Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ix_manager_invitation_acceptances_institution", "institution_id"),
    )


class Department(TimestampMixin, db.Model):
    __tablename__ = "departments"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    name = db.Column(String(160), nullable=False)
    code = db.Column(String(80), nullable=False)
    is_active = db.Column(Boolean, nullable=False, default=True)

    __table_args__ = (
        UniqueConstraint("organization_id", "code", name="uq_departments_org_code"),
        Index("ix_departments_org_active", "organization_id", "is_active"),
    )


class ProfileUpdateRequest(TimestampMixin, db.Model):
    __tablename__ = "profile_update_requests"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(Uuid(as_uuid=True), nullable=False)
    student_id = db.Column(Uuid(as_uuid=True), nullable=False)
    request_type = db.Column(String(40), nullable=False, default="profile_update")
    subject = db.Column(String(240))
    requested_changes = db.Column(JSON, nullable=False)
    status = db.Column(String(24), nullable=False, default="pending")
    reviewed_by_id = db.Column(Uuid(as_uuid=True))
    review_notes = db.Column(Text)
    reviewed_at = db.Column(DateTime(timezone=True))

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "student_id"],
            ["users.organization_id", "users.id"],
            ondelete="CASCADE",
            name="fk_profile_requests_org_student",
        ),
        ForeignKeyConstraint(
            ["organization_id", "reviewed_by_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_profile_requests_org_reviewer",
        ),
        CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="ck_profile_requests_status"),
        Index("ix_profile_requests_org_status", "organization_id", "status"),
    )


class SystemSetting(TimestampMixin, db.Model):
    __tablename__ = "system_settings"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE")
    )
    key = db.Column(String(120), nullable=False)
    value = db.Column(JSON, nullable=False)
    description = db.Column(Text)

    __table_args__ = (
        UniqueConstraint("organization_id", "key", name="uq_system_settings_org_key"),
        Index(
            "uq_system_settings_global_key",
            "key",
            unique=True,
            postgresql_where=text("organization_id IS NULL"),
            sqlite_where=text("organization_id IS NULL"),
        ),
    )


class FileAsset(TimestampMixin, db.Model):
    __tablename__ = "file_assets"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    uploader_id = db.Column(Uuid(as_uuid=True))
    original_filename = db.Column(String(255), nullable=False)
    safe_filename = db.Column(String(255), nullable=False)
    storage_key = db.Column(String(500), nullable=False)
    size_bytes = db.Column(Integer, nullable=False)
    mime_type = db.Column(String(160))
    category = db.Column(String(80), nullable=False)
    sha256 = db.Column(String(64))

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "uploader_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_file_assets_org_uploader",
        ),
        UniqueConstraint("organization_id", "storage_key", name="uq_file_assets_org_key"),
        Index("ix_file_assets_org_category", "organization_id", "category"),
    )


class LicenseActivation(TimestampMixin, db.Model):
    __tablename__ = "license_activations"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    institution_id = db.Column(String(120), nullable=False)
    license_id = db.Column(String(120), nullable=False)
    status = db.Column(String(24), nullable=False)
    payload = db.Column(JSON, nullable=False)

    __table_args__ = (
        Index("ix_license_activations_institution", "institution_id"),
    )


class PlatformAuditEvent(TimestampMixin, db.Model):
    __tablename__ = "platform_audit_events"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    actor = db.Column(String(120), nullable=False)
    action = db.Column(String(80), nullable=False)
    status = db.Column(String(24), nullable=False)
    ip_address = db.Column(String(80))
    details = db.Column(JSON, nullable=False, default=dict)

    __table_args__ = (
        Index("ix_platform_audit_action_created", "action", "created_at"),
    )


class TelemetryHeartbeat(TimestampMixin, db.Model):
    __tablename__ = "telemetry_heartbeats"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    institution_id = db.Column(String(120), nullable=False)
    installation_id = db.Column(String(120), nullable=False)
    application_version = db.Column(String(40), nullable=False)
    license_status = db.Column(String(24), nullable=False)
    health_status = db.Column(String(24), nullable=False)
    storage_bytes = db.Column(Integer)
    database_connected = db.Column(Boolean, nullable=False)

    __table_args__ = (
        Index("ix_telemetry_heartbeats_institution", "institution_id"),
    )


class BackupRecord(db.Model):
    __tablename__ = "backup_records"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = db.Column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE")
    )
    backup_type = db.Column(String(40), nullable=False)
    file_path = db.Column(String(500))
    status = db.Column(String(24), nullable=False)
    size_bytes = db.Column(Integer)
    error_message = db.Column(Text)
    created_by_id = db.Column(Uuid(as_uuid=True))
    created_at = db.Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "created_by_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_backup_records_org_creator",
        ),
        CheckConstraint("status IN ('started', 'completed', 'failed')", name="ck_backup_records_status"),
        Index("ix_backup_records_org_created", "organization_id", "created_at"),
    )
