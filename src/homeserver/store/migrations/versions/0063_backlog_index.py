"""Add backlog_index: one row per GitHub issue (idea, epic, task) with its fate and a search vector.

Revision ID: 0063
Revises: 0062
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import TSVECTOR

revision: str = "0063"
down_revision: str | None = "0062"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "backlog_index",
        sa.Column("number", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("state", sa.String(8), nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("gist", sa.Text, nullable=False, server_default=""),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("state_reason", sa.String(16)),
        sa.Column("parent", sa.Integer),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "tsv",
            TSVECTOR,
            sa.Computed(
                "to_tsvector('danish', immutable_unaccent(title || ' ' || gist))", persisted=True
            ),
        ),
        sa.CheckConstraint("kind IN ('idea', 'epic', 'task')", name="ck_backlog_index_kind"),
        sa.CheckConstraint("state IN ('open', 'built', 'rejected')", name="ck_backlog_index_state"),
    )
    op.create_index("ix_backlog_index_tsv", "backlog_index", ["tsv"], postgresql_using="gin")


def downgrade() -> None:
    op.drop_table("backlog_index")
