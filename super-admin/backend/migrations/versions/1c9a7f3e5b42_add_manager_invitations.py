"""Add signed first-Manager invitation registry."""

from alembic import op
import sqlalchemy as sa


revision = "1c9a7f3e5b42"
down_revision = "537d7c3de048"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "manager_invitations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("invitation_id", sa.String(length=80), nullable=False),
        sa.Column("institution_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["platform_users.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["institution_id"], ["institution_registry.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "status IN ('pending_delivery', 'sent', 'delivery_failed', 'accepted', 'revoked', 'expired')",
            name="ck_manager_invitations_status",
        ),
        sa.UniqueConstraint("invitation_id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index(
        "ix_manager_invitations_institution_status",
        "manager_invitations",
        ["institution_id", "status"],
    )


def downgrade():
    raise RuntimeError(
        "Manager invitation audit records are security state; this migration is forward-only."
    )
