"""Add moot_suggestion: open tasks the world has already finished, and the answer given.

Revision ID: 0067
Revises: 0066
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0067"
down_revision: str | None = "0066"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "moot_suggestion",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("task_id", sa.String(64), nullable=False),
        sa.Column("title", sa.Text, nullable=False, server_default=""),
        sa.Column("signal", sa.String(16), nullable=False),
        sa.Column("why", sa.Text, nullable=False),
        sa.Column("status", sa.String(8), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("answered_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "status IN ('open', 'closed', 'kept')", name="ck_moot_suggestion_status"
        ),
    )
    # at most one open suggestion at a time
    op.create_index(
        "uq_moot_suggestion_open",
        "moot_suggestion",
        ["status"],
        unique=True,
        postgresql_where=sa.text("status = 'open'"),
    )
    op.create_index("ix_moot_suggestion_task", "moot_suggestion", ["task_id"])


def downgrade() -> None:
    op.drop_table("moot_suggestion")
