"""Add almanac_status: next date, verification age and verification task per almanac entry.

Revision ID: 0055
Revises: 0054
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0055"
down_revision: str | None = "0054"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "almanac_status",
        sa.Column("entry_key", sa.String(64), primary_key=True),
        sa.Column("next_date", sa.Date, nullable=False),
        sa.Column("verified_on", sa.Date, nullable=False),
        sa.Column("task_id", sa.String(64)),
        sa.Column("task_for", sa.Date),
    )


def downgrade() -> None:
    op.drop_table("almanac_status")
