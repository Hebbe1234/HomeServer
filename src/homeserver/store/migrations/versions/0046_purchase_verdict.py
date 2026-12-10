"""Add purchase_verdict: the owner's yes/meh/no answer per YNAB transaction.

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0046"
down_revision: str | None = "0045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "purchase_verdict",
        sa.Column("transaction_id", sa.String(64), primary_key=True),
        sa.Column("verdict", sa.String(4), nullable=False),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("verdict IN ('yes', 'meh', 'no')", name="ck_purchase_verdict_verdict"),
    )


def downgrade() -> None:
    op.drop_table("purchase_verdict")
