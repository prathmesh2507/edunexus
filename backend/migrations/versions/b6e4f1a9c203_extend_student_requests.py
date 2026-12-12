"""Add request type and subject support to student requests."""

from alembic import op
import sqlalchemy as sa


revision = "b6e4f1a9c203"
down_revision = "a7f3c2d8e901"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "profile_update_requests",
        sa.Column("request_type", sa.String(length=40), server_default="profile_update", nullable=False),
    )
    op.add_column(
        "profile_update_requests",
        sa.Column("subject", sa.String(length=240), nullable=True),
    )
    op.create_check_constraint(
        "ck_profile_requests_request_type",
        "profile_update_requests",
        "request_type IN ('profile_update', 'leave', 'document', 'academic', 'general')",
    )


def downgrade():
    raise RuntimeError("Student request migration must be forward-only.")
