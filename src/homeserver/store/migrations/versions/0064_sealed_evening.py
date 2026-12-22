"""Add sealed_evening: the monthly secret evening pick and its lifecycle.

Revision ID: 0064
Revises: 0063
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0064"
down_revision: str | None = "0063"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sealed_evening",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("month", sa.String(7), nullable=False, unique=True),
        sa.Column("event", JSONB, nullable=False),
        sa.Column("evening", sa.Date, nullable=False),
        sa.Column("reveal_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="sealed"),
        sa.Column("alternatives", JSONB, nullable=False, server_default="[]"),
        sa.Column("rating", sa.Integer),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('sealed', 'revealed', 'swapped', 'vetoed', 'rated')",
            name="ck_sealed_evening_status",
        ),
    )


def downgrade() -> None:
    op.drop_table("sealed_evening")
