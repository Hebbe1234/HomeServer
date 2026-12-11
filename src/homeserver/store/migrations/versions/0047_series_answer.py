"""Add series_answer: the owner's keep/fortnightly/end answer per dying recurring series.

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0047"
down_revision: str | None = "0046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "series_answer",
        sa.Column("series_id", sa.String(255), primary_key=True),
        sa.Column("answer", sa.String(16), nullable=False),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("silenced_until", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "answer IN ('keep', 'fortnightly', 'end')", name="ck_series_answer_answer"
        ),
    )


def downgrade() -> None:
    op.drop_table("series_answer")
