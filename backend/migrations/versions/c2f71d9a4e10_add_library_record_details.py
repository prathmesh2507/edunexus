"""Preserve library catalog and payment metadata.

Revision ID: c2f71d9a4e10
Revises: e1c4f7b9302a
Create Date: 2026-11-03
"""

from alembic import op
import sqlalchemy as sa


revision = "c2f71d9a4e10"
down_revision = "e1c4f7b9302a"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("library_books") as batch_op:
        batch_op.add_column(
            sa.Column(
                "details",
                sa.JSON(),
                nullable=False,
                server_default=sa.text("'{}'"),
            )
        )
    with op.batch_alter_table("library_fines") as batch_op:
        batch_op.add_column(
            sa.Column(
                "details",
                sa.JSON(),
                nullable=False,
                server_default=sa.text("'{}'"),
            )
        )


def downgrade():
    with op.batch_alter_table("library_fines") as batch_op:
        batch_op.drop_column("details")
    with op.batch_alter_table("library_books") as batch_op:
        batch_op.drop_column("details")
