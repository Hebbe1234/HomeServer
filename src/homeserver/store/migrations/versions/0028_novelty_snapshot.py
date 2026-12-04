"""novelty_snapshot: weekly per-domain novelty index (rut detector).

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "novelty_snapshot",
        sa.Column("week_start", sa.Date, primary_key=True),
        sa.Column("domain", sa.String(32), primary_key=True),
        sa.Column("index", sa.Float, nullable=False),
        sa.Column("new", sa.Integer, nullable=False),
        sa.Column("distinct", sa.Integer, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("novelty_snapshot")
