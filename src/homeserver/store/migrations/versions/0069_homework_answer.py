"""Add homework_answer: Todoist `lektie` tasks the homework desk has answered with a comment.

Revision ID: 0069
Revises: 0068
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0069"
down_revision: str | None = "0068"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "homework_answer",
        sa.Column("task_id", sa.String(32), primary_key=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("comment_id", sa.String(32), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("homework_answer")
