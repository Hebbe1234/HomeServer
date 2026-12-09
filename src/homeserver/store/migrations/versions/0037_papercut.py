"""Add papercut: one-tap "this annoyed me" notes with the context they were logged in.

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "papercut",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("text", sa.Text),
        sa.Column("screen", sa.String(40)),
        sa.Column("card", sa.String(40)),
        sa.Column("device_kind", sa.String(20)),
        sa.Column("build_version", sa.String(64)),
        sa.Column("events", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("dismissed_at", sa.DateTime(timezone=True)),
    )


def downgrade() -> None:
    op.drop_table("papercut")
