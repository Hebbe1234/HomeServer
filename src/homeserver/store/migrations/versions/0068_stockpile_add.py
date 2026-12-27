"""Add stockpile_add: watchlist films the rainy-day stockpile put into Radarr, and their fate.

Revision ID: 0068
Revises: 0067
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0068"
down_revision: str | None = "0067"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "stockpile_add",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("batch", sa.String(32), nullable=False),
        sa.Column("tmdb_id", sa.Integer, nullable=False),
        sa.Column("radarr_id", sa.Integer, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("size_gb", sa.Float, nullable=False, server_default="0"),
        sa.Column("status", sa.String(8), nullable=False, server_default="added"),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('added', 'undone', 'kept')", name="ck_stockpile_add_status"),
    )
    op.create_index("ix_stockpile_add_batch", "stockpile_add", ["batch"])
    op.create_index("ix_stockpile_add_tmdb", "stockpile_add", ["tmdb_id"])


def downgrade() -> None:
    op.drop_table("stockpile_add")
