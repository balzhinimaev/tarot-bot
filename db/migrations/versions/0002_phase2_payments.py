"""Фаза 2: балансы раскладов у пользователей, тариф в платежах

Revision ID: 0002
Revises: 0001
Create Date: 2026-06-12

"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("paid_readings", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "users",
        sa.Column("bonus_readings", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("payments", sa.Column("plan", sa.String(32), nullable=True))


def downgrade() -> None:
    op.drop_column("payments", "plan")
    op.drop_column("users", "bonus_readings")
    op.drop_column("users", "paid_readings")
