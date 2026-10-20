"""Add file metadata, license activation and telemetry models"""
from alembic import op
import sqlalchemy as sa


revision = "d4f6a9c2e1b0"
down_revision = "c2f71d9a4e10"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "file_assets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("uploader_id", sa.Uuid(), nullable=True),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("safe_filename", sa.String(255), nullable=False),
        sa.Column("storage_key", sa.String(500), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("mime_type", sa.String(160), nullable=True),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id", "uploader_id"], ["users.organization_id", "users.id"], name="fk_file_assets_org_uploader", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "storage_key", name="uq_file_assets_org_key"),
    )
    op.create_index("ix_file_assets_org_category", "file_assets", ["organization_id", "category"])

    op.create_table(
        "license_activations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("institution_id", sa.String(120), nullable=False),
        sa.Column("license_id", sa.String(120), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_license_activations_institution", "license_activations", ["institution_id"])

    op.create_table(
        "telemetry_heartbeats",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("institution_id", sa.String(120), nullable=False),
        sa.Column("installation_id", sa.String(120), nullable=False),
        sa.Column("application_version", sa.String(40), nullable=False),
        sa.Column("license_status", sa.String(24), nullable=False),
        sa.Column("health_status", sa.String(24), nullable=False),
        sa.Column("storage_bytes", sa.Integer(), nullable=True),
        sa.Column("database_connected", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_telemetry_heartbeats_institution", "telemetry_heartbeats", ["institution_id"])


def downgrade():
    op.drop_index("ix_telemetry_heartbeats_institution", table_name="telemetry_heartbeats")
    op.drop_table("telemetry_heartbeats")
    op.drop_index("ix_license_activations_institution", table_name="license_activations")
    op.drop_table("license_activations")
    op.drop_index("ix_file_assets_org_category", table_name="file_assets")
    op.drop_table("file_assets")
