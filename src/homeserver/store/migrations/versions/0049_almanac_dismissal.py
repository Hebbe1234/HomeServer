"""Add almanac_dismissal: per-year dismiss or snooze of an admin almanac entry.

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0049"
down_revision: str | None = "0048"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "almanac_dismissal",
        sa.Column("entry_key", sa.String(64), primary_key=True),
        sa.Column("year", sa.Integer, primary_key=True),
        sa.Column("dismissed", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("snoozed_until", sa.Date),
    )


def downgrade() -> None:
    op.drop_table("almanac_dismissal")
