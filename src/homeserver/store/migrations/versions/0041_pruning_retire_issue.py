"""Add pruning_answer.issue_number: the backlog issue a retire answer filed.

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("pruning_answer", sa.Column("issue_number", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("pruning_answer", "issue_number")
