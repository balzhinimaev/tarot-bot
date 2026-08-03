"""Причина отмены платежа от провайдера — диагностика брошенных чекаутов

Revision ID: 0009
Revises: 0008
Create Date: 2026-07-10

"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("payments", sa.Column("failure_reason", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("payments", "failure_reason")
