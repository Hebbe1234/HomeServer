"""Tripwire firing: the observed value, and the samples a for_hours window is judged on.

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tripwire", sa.Column("fired_value", sa.Float))
    op.create_table(
        "tripwire_sample",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("tripwire_id", sa.Integer, nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("value", sa.Float),
    )
    op.create_index("ix_tripwire_sample_tripwire_id", "tripwire_sample", ["tripwire_id"])


def downgrade() -> None:
    op.drop_index("ix_tripwire_sample_tripwire_id", table_name="tripwire_sample")
    op.drop_table("tripwire_sample")
    op.drop_column("tripwire", "fired_value")
