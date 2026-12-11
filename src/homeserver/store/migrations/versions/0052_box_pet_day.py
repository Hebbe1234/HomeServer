"""Add box_pet_day: the box pet's final mood per local day, for streaks and accessories.

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0052"
down_revision: str | None = "0051"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "box_pet_day",
        sa.Column("day", sa.Date, primary_key=True),
        sa.Column("mood", sa.String(16), nullable=False),
        sa.Column("cause", sa.Text, nullable=True),
        sa.Column("healthy", sa.Boolean, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("box_pet_day")
