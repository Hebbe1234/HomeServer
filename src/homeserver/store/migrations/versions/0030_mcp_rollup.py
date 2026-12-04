"""mcp_call_daily and mcp_pair_first_seen: exposure ledger rollup and first-seen pairs.

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "mcp_call_daily",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("token_name", sa.String(64), nullable=False),
        sa.Column("tool", sa.String(64), nullable=False),
        sa.Column("sensitivity", sa.String(16), nullable=False),
        sa.Column("calls", sa.Integer(), nullable=False),
        sa.Column("errors", sa.Integer(), nullable=False),
        sa.Column("rows", sa.Integer(), nullable=False),
        sa.Column("bytes", sa.Integer(), nullable=False),
        sa.UniqueConstraint(
            "day", "token_name", "tool", "sensitivity", name="uq_mcp_call_daily_key"
        ),
    )
    op.create_index("ix_mcp_call_daily_day", "mcp_call_daily", ["day"])
    op.create_table(
        "mcp_pair_first_seen",
        sa.Column("token_name", sa.String(64), primary_key=True),
        sa.Column("tool", sa.String(64), primary_key=True),
        sa.Column("sensitivity", sa.String(16), nullable=False),
        sa.Column("first_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_mcp_pair_first_seen_first_at", "mcp_pair_first_seen", ["first_at"])


def downgrade() -> None:
    op.drop_index("ix_mcp_pair_first_seen_first_at", table_name="mcp_pair_first_seen")
    op.drop_table("mcp_pair_first_seen")
    op.drop_index("ix_mcp_call_daily_day", table_name="mcp_call_daily")
    op.drop_table("mcp_call_daily")
