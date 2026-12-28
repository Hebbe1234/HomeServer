"""Let media_mark hold single seasons: season joins the key, -1 means the whole title.

Revision ID: 0073
Revises: 0072
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0073"
down_revision: str | None = "0072"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "media_mark", sa.Column("season", sa.Integer, nullable=False, server_default="-1")
    )
    op.drop_constraint("media_mark_pkey", "media_mark")
    op.create_primary_key("media_mark_pkey", "media_mark", ["item_id", "season"])


def downgrade() -> None:
    op.execute("DELETE FROM media_mark WHERE season <> -1")
    op.drop_constraint("media_mark_pkey", "media_mark")
    op.drop_column("media_mark", "season")
    op.create_primary_key("media_mark_pkey", "media_mark", ["item_id"])
