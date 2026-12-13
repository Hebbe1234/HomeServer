"""Record which papercuts were filed as issues.

Revision ID: 0059
Revises: 0058
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0059"
down_revision: str | None = "0058"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("papercut", sa.Column("issue_number", sa.Integer, nullable=True))
    op.add_column("papercut", sa.Column("filed_at", sa.DateTime(timezone=True), nullable=True))
    # Papercuts logged before this change are not filed retroactively (no flood on day one).
    op.execute("UPDATE papercut SET filed_at = now()")


def downgrade() -> None:
    op.drop_column("papercut", "filed_at")
    op.drop_column("papercut", "issue_number")
