"""Link academic periods to tenant departments.

Revision ID: e1c4f7b9302a
Revises: 274308a72f14
Create Date: 2026-11-02
"""

from alembic import op
import sqlalchemy as sa


revision = "e1c4f7b9302a"
down_revision = "274308a72f14"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users") as batch_op:
        batch_op.create_foreign_key(
            "fk_users_org_department",
            "organizational_units",
            ["organization_id", "department_id"],
            ["organization_id", "id"],
            ondelete="RESTRICT",
        )
    with op.batch_alter_table("academic_periods") as batch_op:
        batch_op.add_column(sa.Column("department_id", sa.Uuid(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "configuration",
                sa.JSON(),
                nullable=False,
                server_default=sa.text("'{}'"),
            )
        )
        batch_op.create_foreign_key(
            "fk_academic_periods_org_department",
            "organizational_units",
            ["organization_id", "department_id"],
            ["organization_id", "id"],
            ondelete="RESTRICT",
        )


def downgrade():
    with op.batch_alter_table("academic_periods") as batch_op:
        batch_op.drop_constraint(
            "fk_academic_periods_org_department",
            type_="foreignkey",
        )
        batch_op.drop_column("configuration")
        batch_op.drop_column("department_id")
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("fk_users_org_department", type_="foreignkey")
