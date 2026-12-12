"""Add examination scheduling and publication status."""

from alembic import op
import sqlalchemy as sa


revision = "a7f3c2d8e901"
down_revision = "5d8a2c7e4f10"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("assessments", sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("assessments", sa.Column("duration_minutes", sa.Integer(), nullable=True))
    op.add_column("assessments", sa.Column("instructions", sa.Text(), nullable=True))
    op.add_column(
        "assessments",
        sa.Column("status", sa.String(length=24), server_default="draft", nullable=False),
    )
    op.create_check_constraint(
        "ck_assessments_status",
        "assessments",
        "status IN ('draft', 'scheduled', 'completed', 'published', 'archived')",
    )
    op.create_check_constraint(
        "ck_assessments_duration",
        "assessments",
        "duration_minutes IS NULL OR duration_minutes > 0",
    )


def downgrade():
    raise RuntimeError("Examination migration must be forward-only.")
