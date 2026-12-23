"""Add place: shops with a coordinate, geocoded once (detour price, #1553).

Revision ID: 0065
Revises: 0064
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0065"
down_revision: str | None = "0064"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "place",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("norm_name", sa.String(128), nullable=False, unique=True),
        sa.Column("lat", sa.Float),
        sa.Column("lon", sa.Float),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("geocoded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("source IN ('ynab', 'task', 'manual')", name="ck_place_source"),
    )


def downgrade() -> None:
    op.drop_table("place")
