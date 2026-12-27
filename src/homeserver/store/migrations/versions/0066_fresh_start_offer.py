"""Add fresh_start_offer: lapsed goals and rhythms offered a restart at a landmark (#1698).

Revision ID: 0066
Revises: 0065
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0066"
down_revision: str | None = "0065"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "fresh_start_offer",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("item_kind", sa.String(8), nullable=False),
        sa.Column("item_id", sa.String(200), nullable=False),
        sa.Column("item_name", sa.Text, nullable=False),
        sa.Column("days", sa.Integer, nullable=False),
        sa.Column("restart_target", sa.Float, nullable=False),
        sa.Column("landmark_kind", sa.String(8), nullable=False),
        sa.Column("landmark_date", sa.Date, nullable=False),
        sa.Column("landmark_label", sa.Text, nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="offered"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("item_kind IN ('goal', 'rhythm')", name="ck_fresh_start_offer_kind"),
        sa.CheckConstraint(
            "status IN ('offered', 'restarted', 'dropped')", name="ck_fresh_start_offer_status"
        ),
        sa.UniqueConstraint(
            "item_kind", "item_id", "landmark_date", name="uq_fresh_start_offer_item_landmark"
        ),
    )
    op.create_index("ix_fresh_start_offer_landmark_date", "fresh_start_offer", ["landmark_date"])


def downgrade() -> None:
    op.drop_index("ix_fresh_start_offer_landmark_date", table_name="fresh_start_offer")
    op.drop_table("fresh_start_offer")
