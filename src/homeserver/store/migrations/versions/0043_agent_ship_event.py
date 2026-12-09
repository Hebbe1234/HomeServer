"""Add agent_ship_event: merged PRs, closed and created issues with timestamps (numbers only).

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agent_ship_event",
        sa.Column("kind", sa.String(16), primary_key=True),
        sa.Column("number", sa.Integer, primary_key=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("needs_human", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_agent_ship_event_occurred_at", "agent_ship_event", ["occurred_at"])


def downgrade() -> None:
    op.drop_index("ix_agent_ship_event_occurred_at", table_name="agent_ship_event")
    op.drop_table("agent_ship_event")
