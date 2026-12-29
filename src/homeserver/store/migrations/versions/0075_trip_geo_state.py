"""Remember whether a trip's destination was found by the geocoder.

Revision ID: 0075
Revises: 0074
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0075"
down_revision: str | None = "0074"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("trip", sa.Column("geo_state", sa.String(20), nullable=True))


def downgrade() -> None:
    op.drop_column("trip", "geo_state")
