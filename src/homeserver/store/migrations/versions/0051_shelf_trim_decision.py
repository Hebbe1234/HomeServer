"""Add shelf_trim_decision: keep / remove / remind decisions on shelf titles.

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0051"
down_revision: str | None = "0050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "shelf_trim_decision",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("decision", sa.String(8), nullable=False),
        sa.Column("until", sa.DateTime(timezone=True)),
        sa.Column("freed_bytes", sa.BigInteger),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "decision IN ('keep', 'remove', 'remind')", name="ck_shelf_trim_decision_decision"
        ),
    )
    op.create_index("ix_shelf_trim_decision_key", "shelf_trim_decision", ["key"])


def downgrade() -> None:
    op.drop_index("ix_shelf_trim_decision_key", table_name="shelf_trim_decision")
    op.drop_table("shelf_trim_decision")
