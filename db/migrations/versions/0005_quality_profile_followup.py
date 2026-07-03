"""Апгрейд качества раскладов: профиль пользователя + уточняющий вопрос

users: display_name, birth_date (опциональная персонализация раскладов).
readings: follow_up_question/follow_up_answer (одно бесплатное уточнение).

Revision ID: 0005
Revises: 0004
Create Date: 2026-07-03

"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("display_name", sa.String(64), nullable=True))
    op.add_column("users", sa.Column("birth_date", sa.Date(), nullable=True))
    op.add_column("readings", sa.Column("follow_up_question", sa.Text(), nullable=True))
    op.add_column("readings", sa.Column("follow_up_answer", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("readings", "follow_up_answer")
    op.drop_column("readings", "follow_up_question")
    op.drop_column("users", "birth_date")
    op.drop_column("users", "display_name")
