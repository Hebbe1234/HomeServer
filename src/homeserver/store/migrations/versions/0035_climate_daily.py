"""Add climate_daily: daily mean temperature and precipitation of the climate base years.

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "climate_daily",
        sa.Column("day", sa.Date, primary_key=True),
        sa.Column("temp_mean", sa.Float),
        sa.Column("precip_sum", sa.Float),
    )


def downgrade() -> None:
    op.drop_table("climate_daily")
