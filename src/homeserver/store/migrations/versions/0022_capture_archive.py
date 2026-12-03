"""Add the archive outcome of a captured link to capture.

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("capture", sa.Column("archive_status", sa.String(16), nullable=True))
    op.add_column("capture", sa.Column("archive_path", sa.Text(), nullable=True))
    op.add_column("capture", sa.Column("archive_error", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("capture", "archive_error")
    op.drop_column("capture", "archive_path")
    op.drop_column("capture", "archive_status")
