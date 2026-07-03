"""Фаза 4: события лендинга (визиты и клики по CTA)

Revision ID: 0003
Revises: 0002
Create Date: 2026-06-12

"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "landing_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event", sa.String(8), nullable=False),
        sa.Column("payload", sa.String(64), nullable=False),
        sa.Column("utm_source", sa.String(64), nullable=True),
        sa.Column("utm_medium", sa.String(64), nullable=True),
        sa.Column("utm_campaign", sa.String(64), nullable=True),
        sa.Column("utm_content", sa.String(64), nullable=True),
        sa.Column("referer", sa.String(256), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_landing_events_payload", "landing_events", ["payload"])
    op.create_index("ix_landing_events_event_created", "landing_events", ["event", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_landing_events_event_created", table_name="landing_events")
    op.drop_index("ix_landing_events_payload", table_name="landing_events")
    op.drop_table("landing_events")
