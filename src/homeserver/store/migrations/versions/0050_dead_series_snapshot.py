"""Add dead_series_snapshot: the weekly list of dying recurring series.

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0050"
down_revision: str | None = "0049"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "dead_series_snapshot",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("taken_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("candidates", JSONB, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("dead_series_snapshot")
