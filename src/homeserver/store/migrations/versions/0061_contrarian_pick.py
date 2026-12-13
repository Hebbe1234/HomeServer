"""Add contrarian_pick: the monthly contrarian film pick and the owner's verdict.

Revision ID: 0061
Revises: 0060
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0061"
down_revision: str | None = "0060"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "contrarian_pick",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("month", sa.String(7), nullable=False, unique=True),
        sa.Column("tmdb_id", sa.Integer),
        sa.Column("title", sa.Text),
        sa.Column("year", sa.Integer),
        sa.Column("poster_path", sa.Text),
        sa.Column("reason", sa.Text),
        sa.Column("available_on", sa.String(16), nullable=False),
        sa.Column("skip_reason", sa.String(24)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verdict", sa.String(16)),
        sa.Column("verdict_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "available_on IN ('jellyfin', 'streaming', 'none')",
            name="ck_contrarian_pick_available_on",
        ),
        sa.CheckConstraint(
            "verdict IS NULL OR verdict IN ('loved', 'fine', 'not_for_me')",
            name="ck_contrarian_pick_verdict",
        ),
    )


def downgrade() -> None:
    op.drop_table("contrarian_pick")
