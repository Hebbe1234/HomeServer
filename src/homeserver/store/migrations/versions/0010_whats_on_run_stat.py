"""Add whats_on_run_stat: per adapter run stats for the What's on drift sentinel.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "whats_on_run_stat",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("adapter", sa.String(48), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("events", sa.Integer(), nullable=False),
        sa.Column("valid_share", sa.Float(), nullable=False),
        sa.Column("median_span_days", sa.Float(), nullable=True),
    )
    op.create_index("ix_whats_on_run_stat_adapter_at", "whats_on_run_stat", ["adapter", "at"])


def downgrade() -> None:
    op.drop_index("ix_whats_on_run_stat_adapter_at", table_name="whats_on_run_stat")
    op.drop_table("whats_on_run_stat")
