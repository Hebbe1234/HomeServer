"""Add capture: things shared to the hub (links and notes) waiting to be triaged.

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "capture",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("app", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="new"),
        sa.CheckConstraint("kind IN ('link', 'text')", name="ck_capture_kind"),
        sa.CheckConstraint(
            "status IN ('new', 'archived', 'task', 'dismissed')", name="ck_capture_status"
        ),
    )
    op.create_index("ix_capture_created_at", "capture", ["created_at"])
    op.create_index("ix_capture_url_created_at", "capture", ["url", "created_at"])


def downgrade() -> None:
    op.drop_table("capture")
