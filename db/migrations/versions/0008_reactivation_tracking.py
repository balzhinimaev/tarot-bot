"""Учёт реактивационных писем: когда слали и сколько раз (антиспам)

Revision ID: 0008
Revises: 0007
Create Date: 2026-07-07

"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("reactivation_sent_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "users",
        sa.Column("reactivation_count", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("users", "reactivation_count")
    op.drop_column("users", "reactivation_sent_at")
