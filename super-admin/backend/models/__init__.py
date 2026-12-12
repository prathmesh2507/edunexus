import uuid

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, JSON, String, Text, Uuid, func

from extensions import db


class TimestampMixin:
    created_at = db.Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = db.Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class PlatformUser(TimestampMixin, db.Model):
    __tablename__ = "platform_users"
    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = db.Column(String(320), nullable=False, unique=True)
    full_name = db.Column(String(200), nullable=False)
    password_hash = db.Column(String(255), nullable=False)
    role = db.Column(String(40), nullable=False)
    is_active = db.Column(Boolean, nullable=False, default=True)
    mfa_secret_encrypted = db.Column(Text, nullable=False)
    pending_mfa_secret_encrypted = db.Column(Text)
    recovery_code_hashes = db.Column(JSON, nullable=False, default=list)
    failed_login_count = db.Column(Integer, nullable=False, default=0)
    locked_until = db.Column(DateTime(timezone=True))
    last_login_at = db.Column(DateTime(timezone=True))


class PlatformSession(TimestampMixin, db.Model):
    __tablename__ = "platform_sessions"
    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = db.Column(Uuid(as_uuid=True), ForeignKey("platform_users.id", ondelete="CASCADE"), nullable=False)
    jti = db.Column(String(120), nullable=False, unique=True)
    expires_at = db.Column(DateTime(timezone=True), nullable=False)
    revoked_at = db.Column(DateTime(timezone=True))
    ip_address = db.Column(String(80))
    user_agent = db.Column(String(400))


class PlatformRole(TimestampMixin, db.Model):
    __tablename__ = "platform_roles"
    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code = db.Column(String(40), nullable=False, unique=True)
    name = db.Column(String(120), nullable=False)
    description = db.Column(Text)
    permissions = db.Column(JSON, nullable=False, default=list)
    is_system = db.Column(Boolean, nullable=False, default=True)


class PlatformPermission(db.Model):
    __tablename__ = "platform_permissions"
    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code = db.Column(String(100), nullable=False, unique=True)
    description = db.Column(Text)


class InstitutionRegistry(TimestampMixin, db.Model):
    __tablename__ = "institution_registry"
    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    institution_code = db.Column(String(80), nullable=False, unique=True)
    name = db.Column(String(200), nullable=False)
    institution_type = db.Column(String(80), nullable=False)
    contact_person = db.Column(String(200))
    official_email = db.Column(String(320), nullable=False)
    phone = db.Column(String(50))
    address = db.Column(Text)
    city = db.Column(String(120))
    state = db.Column(String(120))
    country = db.Column(String(120))
    website = db.Column(String(300))
    status = db.Column(String(24), nullable=False, default="pending")
    notes = db.Column(Text)
    onboarding_step = db.Column(Integer, nullable=False, default=1)
    onboarding_data = db.Column(JSON, nullable=False, default=dict)
    archived_at = db.Column(DateTime(timezone=True))

    __table_args__ = (
        Index("ix_institution_registry_status_created", "status", "created_at"),
        Index("ix_institution_registry_name", "name"),
    )


class ManagerInvitation(TimestampMixin, db.Model):
    __tablename__ = "manager_invitations"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    invitation_id = db.Column(String(80), nullable=False, unique=True)
    institution_id = db.Column(
        Uuid(as_uuid=True),
        ForeignKey("institution_registry.id", ondelete="RESTRICT"),
        nullable=False,
    )
    email = db.Column(String(320), nullable=False)
    token_hash = db.Column(String(64), nullable=False, unique=True)
    status = db.Column(String(24), nullable=False, default="pending_delivery")
    expires_at = db.Column(DateTime(timezone=True), nullable=False)
    created_by_id = db.Column(
        Uuid(as_uuid=True),
        ForeignKey("platform_users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    accepted_at = db.Column(DateTime(timezone=True))
    revoked_at = db.Column(DateTime(timezone=True))

    __table_args__ = (
        Index("ix_manager_invitations_institution_status", "institution_id", "status"),
        CheckConstraint(
            "status IN ('pending_delivery', 'sent', 'delivery_failed', 'accepted', 'revoked', 'expired')",
            name="ck_manager_invitations_status",
        ),
    )


class SubscriptionPlan(TimestampMixin, db.Model):
    __tablename__ = "subscription_plans"
    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code = db.Column(String(50), nullable=False, unique=True)
    name = db.Column(String(120), nullable=False)
    description = db.Column(Text)
    price_metadata = db.Column(JSON, nullable=False, default=dict)
    billing_period = db.Column(String(40), nullable=False, default="annual")
    limits = db.Column(JSON, nullable=False, default=dict)
    modules = db.Column(JSON, nullable=False, default=list)
    license_duration_days = db.Column(Integer, nullable=False, default=365)
    support_level = db.Column(String(80), nullable=False, default="standard")
    entitlements = db.Column(JSON, nullable=False, default=dict)
    is_active = db.Column(Boolean, nullable=False, default=True)


class InstitutionSubscription(TimestampMixin, db.Model):
    __tablename__ = "institution_subscriptions"
    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    institution_id = db.Column(Uuid(as_uuid=True), ForeignKey("institution_registry.id", ondelete="RESTRICT"), nullable=False)
    plan_id = db.Column(Uuid(as_uuid=True), ForeignKey("subscription_plans.id", ondelete="RESTRICT"), nullable=False)
    status = db.Column(String(24), nullable=False, default="active")
    starts_on = db.Column(Date, nullable=False)
    ends_on = db.Column(Date)
    commercial_notes = db.Column(Text)


class PlatformLicense(TimestampMixin, db.Model):
    __tablename__ = "platform_licenses"
    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    license_id = db.Column(String(120), nullable=False, unique=True)
    institution_id = db.Column(Uuid(as_uuid=True), ForeignKey("institution_registry.id", ondelete="RESTRICT"), nullable=False)
    plan_id = db.Column(Uuid(as_uuid=True), ForeignKey("subscription_plans.id", ondelete="RESTRICT"), nullable=False)
    status = db.Column(String(24), nullable=False, default="active")
    issued_on = db.Column(Date, nullable=False)
    expires_on = db.Column(Date, nullable=False)
    student_limit = db.Column(Integer, nullable=False)
    enabled_modules = db.Column(JSON, nullable=False, default=list)
    grace_days = db.Column(Integer, nullable=False, default=7)
    license_version = db.Column(Integer, nullable=False, default=1)
    signed_document = db.Column(JSON, nullable=False)
    revoked_at = db.Column(DateTime(timezone=True))
    __table_args__ = (Index("ix_platform_licenses_institution_status", "institution_id", "status"),)


class DeploymentRegistry(TimestampMixin, db.Model):
    __tablename__ = "deployment_registry"
    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    institution_id = db.Column(Uuid(as_uuid=True), ForeignKey("institution_registry.id", ondelete="RESTRICT"), nullable=False)
    installation_id = db.Column(String(120), nullable=False, unique=True)
    deployment_type = db.Column(String(40), nullable=False)
    application_url = db.Column(String(500))
    software_version = db.Column(String(80))
    environment = db.Column(String(40), nullable=False, default="production")
    health_status = db.Column(String(24), nullable=False, default="unknown")
    registration_status = db.Column(String(24), nullable=False, default="active")
    update_mode = db.Column(String(24), nullable=False, default="manual")
    update_window = db.Column(String(120))
    telemetry_enabled = db.Column(Boolean, nullable=False, default=False)
    heartbeat_secret_hash = db.Column(String(255), nullable=False)
    last_heartbeat_at = db.Column(DateTime(timezone=True))
    storage_usage_bytes = db.Column(Integer)
    database_connected = db.Column(Boolean)
    __table_args__ = (Index("ix_deployment_registry_institution", "institution_id"),)


class DeploymentHeartbeat(TimestampMixin, db.Model):
    __tablename__ = "deployment_heartbeats"
    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    deployment_id = db.Column(Uuid(as_uuid=True), ForeignKey("deployment_registry.id", ondelete="CASCADE"), nullable=False)
    health_status = db.Column(String(24), nullable=False)
    software_version = db.Column(String(80))
    storage_usage_bytes = db.Column(Integer)
    database_connected = db.Column(Boolean, nullable=False)
    __table_args__ = (Index("ix_deployment_heartbeats_deployment_created", "deployment_id", "created_at"),)


class SoftwareRelease(TimestampMixin, db.Model):
    __tablename__ = "software_releases"
    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    version = db.Column(String(40), nullable=False, unique=True)
    release_notes = db.Column(Text, nullable=False)
    compatibility = db.Column(JSON, nullable=False, default=dict)
    is_security_update = db.Column(Boolean, nullable=False, default=False)
    requires_migration = db.Column(Boolean, nullable=False, default=False)
    artifact_filename = db.Column(String(255), nullable=False)
    artifact_path = db.Column(String(600), nullable=False)
    artifact_sha256 = db.Column(String(64), nullable=False)
    manifest = db.Column(JSON, nullable=False)
    manifest_signature = db.Column(Text, nullable=False)
    status = db.Column(String(24), nullable=False, default="draft")
    published_at = db.Column(DateTime(timezone=True))


class UpdateJob(TimestampMixin, db.Model):
    __tablename__ = "update_jobs"
    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    deployment_id = db.Column(Uuid(as_uuid=True), ForeignKey("deployment_registry.id", ondelete="RESTRICT"), nullable=False)
    release_id = db.Column(Uuid(as_uuid=True), ForeignKey("software_releases.id", ondelete="RESTRICT"), nullable=False)
    mode = db.Column(String(24), nullable=False)
    status = db.Column(String(48), nullable=False, default="pending_institution_approval")
    scheduled_for = db.Column(DateTime(timezone=True))
    result_details = db.Column(JSON, nullable=False, default=dict)


class SupportTicket(TimestampMixin, db.Model):
    __tablename__ = "support_tickets"
    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ticket_code = db.Column(String(40), nullable=False, unique=True)
    institution_id = db.Column(Uuid(as_uuid=True), ForeignKey("institution_registry.id", ondelete="RESTRICT"), nullable=False)
    subject = db.Column(String(240), nullable=False)
    description = db.Column(Text, nullable=False)
    priority = db.Column(String(20), nullable=False, default="normal")
    category = db.Column(String(80), nullable=False, default="general")
    status = db.Column(String(32), nullable=False, default="open")
    assigned_user_id = db.Column(Uuid(as_uuid=True), ForeignKey("platform_users.id", ondelete="SET NULL"))
    resolution_details = db.Column(Text)
    __table_args__ = (Index("ix_support_tickets_status_created", "status", "created_at"),)


class SupportMessage(TimestampMixin, db.Model):
    __tablename__ = "support_messages"
    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ticket_id = db.Column(Uuid(as_uuid=True), ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False)
    author_user_id = db.Column(Uuid(as_uuid=True), ForeignKey("platform_users.id", ondelete="RESTRICT"), nullable=False)
    body = db.Column(Text, nullable=False)
    visibility = db.Column(String(24), nullable=False, default="internal")


class PlatformNotification(TimestampMixin, db.Model):
    __tablename__ = "platform_notifications"
    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    category = db.Column(String(40), nullable=False)
    title = db.Column(String(240), nullable=False)
    body = db.Column(Text, nullable=False)
    resource_type = db.Column(String(80))
    resource_id = db.Column(String(120))
    read_at = db.Column(DateTime(timezone=True))


class PlatformBackupRecord(TimestampMixin, db.Model):
    __tablename__ = "platform_backup_records"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    backup_type = db.Column(String(40), nullable=False)
    file_path = db.Column(String(600), nullable=False)
    status = db.Column(String(24), nullable=False, default="started")
    size_bytes = db.Column(Integer)
    sha256 = db.Column(String(64))
    error_message = db.Column(Text)
    created_by_id = db.Column(
        Uuid(as_uuid=True),
        ForeignKey("platform_users.id", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint(
            "backup_type IN ('database', 'artifacts')",
            name="ck_platform_backup_type",
        ),
        CheckConstraint(
            "status IN ('started', 'completed', 'failed')",
            name="ck_platform_backup_status",
        ),
        Index("ix_platform_backups_type_created", "backup_type", "created_at"),
    )


class PlatformAuditLog(db.Model):
    __tablename__ = "platform_audit_logs"
    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    actor_id = db.Column(Uuid(as_uuid=True), ForeignKey("platform_users.id", ondelete="SET NULL"))
    actor_role = db.Column(String(40))
    action = db.Column(String(100), nullable=False)
    resource_type = db.Column(String(80), nullable=False)
    resource_id = db.Column(String(120))
    result = db.Column(String(24), nullable=False)
    ip_address = db.Column(String(80))
    sanitized_metadata = db.Column(JSON, nullable=False, default=dict)
    created_at = db.Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    __table_args__ = (Index("ix_platform_audit_created", "created_at"),)
