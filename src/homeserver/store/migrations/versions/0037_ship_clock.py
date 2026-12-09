"""Add ship_sample and ship_run: daily ship-clock samples and collector run log.

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ship_sample",
        sa.Column("sample_date", sa.Date(), primary_key=True),
        sa.Column("closed_agent", sa.Integer(), nullable=False),
        sa.Column("closed_human", sa.Integer(), nullable=False),
        sa.Column("median_merge_hours", sa.Float()),
        sa.Column("median_start_hours", sa.Float()),
        sa.Column("queue_length", sa.Integer(), nullable=False),
        sa.Column("stalled_human", sa.Integer(), nullable=False),
        sa.Column("avg_children", sa.Float()),
        sa.Column("sampled_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "ship_run",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("error", sa.String(200)),
    )


def downgrade() -> None:
    op.drop_table("ship_run")
    op.drop_table("ship_sample")
