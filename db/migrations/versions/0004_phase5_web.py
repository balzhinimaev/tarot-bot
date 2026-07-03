"""Фаза 5: веб-продукт — пользователи сайта и платежи (телефон + ЮKassa)

Revision ID: 0004
Revises: 0003
Create Date: 2026-06-13

"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "web_users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("source", sa.String(128), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("paid_readings", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("subscription_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_web_users_phone", "web_users", ["phone"], unique=True)
    op.create_index("ix_web_users_source", "web_users", ["source"])

    op.create_table(
        "web_payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("web_user_id", sa.Integer(), sa.ForeignKey("web_users.id"), nullable=False),
        sa.Column("plan", sa.String(32), nullable=False),
        sa.Column("amount_rub", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("provider_payment_id", sa.String(128), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_web_payments_web_user_id", "web_payments", ["web_user_id"])
    op.create_index(
        "ix_web_payments_provider_payment_id",
        "web_payments",
        ["provider_payment_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_web_payments_provider_payment_id", table_name="web_payments")
    op.drop_index("ix_web_payments_web_user_id", table_name="web_payments")
    op.drop_table("web_payments")
    op.drop_index("ix_web_users_source", table_name="web_users")
    op.drop_index("ix_web_users_phone", table_name="web_users")
    op.drop_table("web_users")
