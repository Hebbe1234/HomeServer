"""Saved page arrangements of the web app, newest is current.

Revision ID: 0078
Revises: 0077
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0078"
down_revision: str | None = "0077"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ui_layout",
        sa.Column("version", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("base_version", sa.Integer),
        sa.Column("doc", postgresql.JSONB, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("ui_layout")
