"""Add institutional fee structures, assignments, and manual payments."""

from alembic import op
import sqlalchemy as sa


revision = "5d8a2c7e4f10"
down_revision = "4b1f8d2a6c90"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "fee_structures",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("academic_period_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("amount >= 0", name="ck_fee_structures_amount"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["organization_id", "academic_period_id"],
            ["academic_periods.organization_id", "academic_periods.id"],
            ondelete="RESTRICT",
            name="fk_fee_structures_org_period",
        ),
        sa.UniqueConstraint("organization_id", "id", name="uq_fee_structures_org_id"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_fee_structures_org_active",
        "fee_structures",
        ["organization_id", "is_active"],
        unique=False,
    )

    op.create_table(
        "student_fee_assignments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("fee_structure_id", sa.Uuid(), nullable=False),
        sa.Column("concession_amount", sa.Numeric(precision=12, scale=2), server_default="0", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="pending", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("concession_amount >= 0", name="ck_student_fee_concession"),
        sa.CheckConstraint(
            "status IN ('pending', 'partial', 'paid', 'waived')",
            name="ck_student_fee_status",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "student_id"],
            ["users.organization_id", "users.id"],
            ondelete="CASCADE",
            name="fk_student_fees_org_student",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "fee_structure_id"],
            ["fee_structures.organization_id", "fee_structures.id"],
            ondelete="RESTRICT",
            name="fk_student_fees_org_structure",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "id", name="uq_student_fee_assignments_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "student_id",
            "fee_structure_id",
            name="uq_student_fee_assignment",
        ),
    )
    op.create_index(
        "ix_student_fees_org_student_status",
        "student_fee_assignments",
        ["organization_id", "student_id", "status"],
        unique=False,
    )

    op.create_table(
        "fee_payments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("recorded_by_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("method", sa.String(length=40), nullable=False),
        sa.Column("reference", sa.String(length=160), nullable=True),
        sa.Column("idempotency_key", sa.String(length=160), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_fee_payments_amount"),
        sa.CheckConstraint(
            "method IN ('cash', 'bank_transfer', 'cheque', 'manual_online')",
            name="ck_fee_payments_method",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "assignment_id"],
            ["student_fee_assignments.organization_id", "student_fee_assignments.id"],
            ondelete="RESTRICT",
            name="fk_fee_payments_org_assignment",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "student_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_fee_payments_org_student",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "recorded_by_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_fee_payments_org_recorder",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_fee_payments_org_student",
        "fee_payments",
        ["organization_id", "student_id"],
        unique=False,
    )
    op.create_index(
        "uq_fee_payments_org_reference",
        "fee_payments",
        ["organization_id", "reference"],
        unique=True,
        postgresql_where=sa.text("reference IS NOT NULL"),
        sqlite_where=sa.text("reference IS NOT NULL"),
    )
    op.create_index(
        "uq_fee_payments_org_idempotency",
        "fee_payments",
        ["organization_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "fee_installments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="pending", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_fee_installments_amount"),
        sa.CheckConstraint(
            "status IN ('pending', 'partial', 'paid', 'waived')",
            name="ck_fee_installments_status",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "assignment_id"],
            ["student_fee_assignments.organization_id", "student_fee_assignments.id"],
            ondelete="CASCADE",
            name="fk_fee_installments_org_assignment",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "id", name="uq_fee_installments_org_id"),
    )
    op.create_index(
        "ix_fee_installments_org_assignment",
        "fee_installments",
        ["organization_id", "assignment_id"],
        unique=False,
    )

    op.create_table(
        "scholarship_concessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("approved_by_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("amount >= 0", name="ck_scholarship_concessions_amount"),
        sa.ForeignKeyConstraint(
            ["organization_id", "assignment_id"],
            ["student_fee_assignments.organization_id", "student_fee_assignments.id"],
            ondelete="CASCADE",
            name="fk_scholarship_concessions_org_assignment",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "student_id"],
            ["users.organization_id", "users.id"],
            ondelete="CASCADE",
            name="fk_scholarship_concessions_org_student",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "approved_by_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_scholarship_concessions_org_approver",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "id", name="uq_scholarship_concessions_org_id"),
    )
    op.create_index(
        "ix_scholarship_concessions_org_assignment",
        "scholarship_concessions",
        ["organization_id", "assignment_id"],
        unique=False,
    )


def downgrade():
    raise RuntimeError("Finance migration must be forward-only.")
