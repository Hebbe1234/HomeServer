"""Add gap_read_feedback: read / skip taps on gap-read offers.

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "gap_read_feedback",
        sa.Column("item_id", sa.String(40), primary_key=True),
        sa.Column("action", sa.String(8), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("action IN ('read', 'skip')", name="ck_gap_read_action"),
    )


def downgrade() -> None:
    op.drop_table("gap_read_feedback")
