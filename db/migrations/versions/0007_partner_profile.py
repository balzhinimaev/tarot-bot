"""Портрет пары: сохранённый партнёр для раскладов на отношения

Revision ID: 0007
Revises: 0006
Create Date: 2026-07-05

"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("partner_name", sa.String(64), nullable=True))
    op.add_column("users", sa.Column("partner_birth_date", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "partner_birth_date")
    op.drop_column("users", "partner_name")
