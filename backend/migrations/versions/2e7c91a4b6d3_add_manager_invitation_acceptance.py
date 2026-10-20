"""Add replay-protected first-Manager invitation acceptance records."""

from alembic import op
import sqlalchemy as sa


revision = "2e7c91a4b6d3"
down_revision = "f6a8b2c4d9e1"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "manager_invitation_acceptances",
        sa.Column("invitation_id", sa.String(length=80), nullable=False),
        sa.Column("institution_id", sa.String(length=120), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("manager_user_id", sa.Uuid(), nullable=False),
        sa.Column("invited_email", sa.String(length=320), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "accepted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["manager_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("invitation_id"),
    )
    op.create_index(
        "ix_manager_invitation_acceptances_institution",
        "manager_invitation_acceptances",
        ["institution_id"],
    )


def downgrade():
    raise RuntimeError(
        "Invitation replay records are security state; this migration is forward-only."
    )
