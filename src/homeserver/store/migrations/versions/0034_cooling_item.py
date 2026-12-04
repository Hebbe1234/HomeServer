"""Add cooling_item: the cooling-off drawer (things to buy, parked until a decision day).

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cooling_item",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("price_dkk", sa.Integer, nullable=False),
        sa.Column("link", sa.String(2000)),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decide_on", sa.Date, nullable=False),
        sa.Column("outcome", sa.String(8)),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("snoozed_count", sa.Integer, nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_table("cooling_item")
