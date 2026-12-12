"""Add company_day (visit-level, pruned after 90 days) and company_week (weekly rollup).

Only counts, hours and salted hashes of guest MACs are stored: no names, no raw MACs.

Revision ID: 0054
Revises: 0053
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0054"
down_revision: str | None = "0053"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "company_day",
        sa.Column("day", sa.Date, primary_key=True),
        sa.Column("evening_with_company", sa.Boolean, nullable=False),
        sa.Column("shared_meals", sa.Integer, nullable=False),
        sa.Column("visit_minutes", sa.Integer, nullable=False),
        sa.Column("guest_hashes", JSONB, nullable=False),
    )
    op.create_table(
        "company_week",
        sa.Column("week_start", sa.Date, primary_key=True),
        sa.Column("evenings_with_company", sa.Integer, nullable=False),
        sa.Column("shared_meals", sa.Integer, nullable=False),
        sa.Column("visit_hours", sa.Float, nullable=False),
        sa.Column("guest_devices", sa.Integer, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("company_week")
    op.drop_table("company_day")
