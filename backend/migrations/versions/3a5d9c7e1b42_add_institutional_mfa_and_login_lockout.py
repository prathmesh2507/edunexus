"""Add institution-local MFA and login lockout fields."""

from alembic import op
import sqlalchemy as sa


revision = "3a5d9c7e1b42"
down_revision = "2e7c91a4b6d3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("mfa_secret_encrypted", sa.Text(), nullable=True))
    op.add_column(
        "users",
        sa.Column("pending_mfa_secret_encrypted", sa.Text(), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column(
            "mfa_enabled",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "recovery_code_hashes",
            sa.JSON(),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "failed_login_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )
    op.add_column("users", sa.Column("locked_until", sa.DateTime(timezone=True)))
    op.add_column(
        "users",
        sa.Column("email_verified_at", sa.DateTime(timezone=True)),
    )

def downgrade():
    raise RuntimeError(
        "MFA enrollment and recovery state must not be discarded; this migration is forward-only."
    )
