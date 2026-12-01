"""Add ui_event_daily: per-day UI interaction counts (roll-ups only, no raw events).

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ui_event_daily",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("day", sa.Date, nullable=False),
        sa.Column("card_id", sa.String(40), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("device_id", sa.String(64), nullable=False),
        sa.Column("count", sa.Integer, nullable=False, server_default="0"),
        sa.UniqueConstraint("day", "card_id", "kind", "device_id", name="uq_ui_event_daily_key"),
    )
    op.create_index("ix_ui_event_daily_day", "ui_event_daily", ["day"])


def downgrade() -> None:
    op.drop_index("ix_ui_event_daily_day", table_name="ui_event_daily")
    op.drop_table("ui_event_daily")
