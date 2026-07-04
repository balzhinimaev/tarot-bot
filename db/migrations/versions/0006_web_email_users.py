"""Веб-версия: единые пользователи — email-идентичность в users

users.tg_id становится nullable (веб-юзеры без Telegram), добавляется
users.email с уникальным индексом (Postgres допускает несколько NULL).

Таблицы web_users/web_payments остаются в БД как legacy (код удалён,
реальных пользователей в них не было — SMS-регистрация всегда была заглушкой).

ВНИМАНИЕ: downgrade упадёт, если появились email-only пользователи
(tg_id IS NULL) — сначала их нужно удалить или проставить tg_id.

Revision ID: 0006
Revises: 0005
Create Date: 2026-07-04

"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("users", "tg_id", existing_type=sa.BigInteger(), nullable=True)
    op.add_column("users", sa.Column("email", sa.String(255), nullable=True))
    op.create_index("ix_users_email", "users", ["email"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_users_email", table_name="users")
    op.drop_column("users", "email")
    op.alter_column("users", "tg_id", existing_type=sa.BigInteger(), nullable=False)
