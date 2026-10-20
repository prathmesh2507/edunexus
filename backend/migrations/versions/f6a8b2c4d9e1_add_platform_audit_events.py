"""Add persistent platform control-plane audit events."""

from alembic import op
import sqlalchemy as sa


revision = "f6a8b2c4d9e1"
down_revision = "d4f6a9c2e1b0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "platform_audit_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("actor", sa.String(120), nullable=False),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("ip_address", sa.String(80), nullable=True),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_platform_audit_action_created",
        "platform_audit_events",
        ["action", "created_at"],
    )


def downgrade():
    op.drop_index("ix_platform_audit_action_created", table_name="platform_audit_events")
    op.drop_table("platform_audit_events")
