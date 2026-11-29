"""Add archive_item: the local copy of an Instapaper bookmark's page.

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "archive_item",
        sa.Column("bookmark_id", sa.BigInteger(), primary_key=True),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("path", sa.Text(), nullable=True),
        sa.Column("bytes", sa.BigInteger(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'saved', 'blocked', 'failed', 'gone')", name="ck_archive_status"
        ),
    )
    op.create_index("ix_archive_item_status", "archive_item", ["status"])


def downgrade() -> None:
    op.drop_index("ix_archive_item_status", table_name="archive_item")
    op.drop_table("archive_item")
