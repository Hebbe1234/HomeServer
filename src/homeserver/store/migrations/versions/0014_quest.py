"""Add quest: side-quest proposals and their lifecycle.

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "quest",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("week", sa.String(16), nullable=False),
        sa.Column("event_ref", sa.String(255), nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("detail", JSONB, nullable=False, server_default="{}"),
        sa.CheckConstraint(
            "status IN ('proposed', 'accepted', 'swapped', 'went', 'expired')",
            name="ck_quest_status",
        ),
    )
    op.create_index("ix_quest_week", "quest", ["week"])
    op.create_index(
        "uq_quest_open_per_period",
        "quest",
        ["week"],
        unique=True,
        postgresql_where=sa.text("status IN ('proposed', 'accepted')"),
    )


def downgrade() -> None:
    op.drop_table("quest")
