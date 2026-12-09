"""Add papercut_cluster: which recurring papercut clusters were already filed as issues.

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0042"
down_revision: str | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "papercut_cluster",
        sa.Column("key", sa.String(200), primary_key=True),
        sa.Column("issue_number", sa.Integer, nullable=False),
        sa.Column("filed_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("papercut_cluster")
