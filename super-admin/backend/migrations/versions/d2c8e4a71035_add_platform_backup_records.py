"""Add separate Super Admin platform backup metadata."""

from alembic import op
import sqlalchemy as sa


revision = "d2c8e4a71035"
down_revision = "1c9a7f3e5b42"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "platform_backup_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("backup_type", sa.String(length=40), nullable=False),
        sa.Column("file_path", sa.String(length=600), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="started", nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("backup_type IN ('database', 'artifacts')", name="ck_platform_backup_type"),
        sa.CheckConstraint("status IN ('started', 'completed', 'failed')", name="ck_platform_backup_status"),
        sa.ForeignKeyConstraint(["created_by_id"], ["platform_users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_platform_backups_type_created",
        "platform_backup_records",
        ["backup_type", "created_at"],
        unique=False,
    )


def downgrade():
    raise RuntimeError("Platform backup migration must be forward-only.")
