"""Add wish_event: one row per MCP tool call or search with its outcome class (no arguments).

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "wish_event",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("outcome", sa.String(8), nullable=False),
        sa.Column("duration_ms", sa.Integer, nullable=False),
        sa.Column("term", sa.String(80)),
    )
    op.create_index("ix_wish_event_ts", "wish_event", ["ts"])


def downgrade() -> None:
    op.drop_index("ix_wish_event_ts", table_name="wish_event")
    op.drop_table("wish_event")
