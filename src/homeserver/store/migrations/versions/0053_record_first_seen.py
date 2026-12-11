"""Add records.first_seen_at: when a record was first stored, untouched by later re-saves.

`observed_at` moves on every upsert, so counting by it made every re-saved snapshot look new.

Revision ID: 0053
Revises: 0052
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0053"
down_revision: str | None = "0052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("records", sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE records SET first_seen_at = observed_at")
    op.alter_column("records", "first_seen_at", nullable=False)
    op.create_index("ix_records_first_seen_at", "records", ["first_seen_at"])


def downgrade() -> None:
    op.drop_index("ix_records_first_seen_at", table_name="records")
    op.drop_column("records", "first_seen_at")
