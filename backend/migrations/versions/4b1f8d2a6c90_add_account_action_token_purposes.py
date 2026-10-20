"""Support activation, verification, and password-reset tokens."""

from alembic import op
import sqlalchemy as sa


revision = "4b1f8d2a6c90"
down_revision = "3a5d9c7e1b42"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "password_reset_tokens",
        sa.Column(
            "purpose",
            sa.String(length=32),
            server_default="password_reset",
            nullable=False,
        ),
    )
    op.create_index(
        "ix_account_action_tokens_user_purpose_used_expiry",
        "password_reset_tokens",
        ["user_id", "purpose", "used", "expires_at"],
        unique=False,
    )


def downgrade():
    raise RuntimeError(
        "Account action tokens must not lose their purpose; this migration is forward-only."
    )
