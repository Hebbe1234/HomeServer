"""NFC tap tags and their events (#1464)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0058"
down_revision: str | None = "0057"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tap_tag",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("label", sa.String(200), nullable=False),
        sa.Column("action_kind", sa.String(8), nullable=False),
        sa.Column("ack_key", sa.String(100)),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.CheckConstraint("action_kind IN ('log', 'ack')", name="ck_tap_tag_kind"),
        sa.CheckConstraint(
            "action_kind <> 'ack' OR ack_key IS NOT NULL", name="ck_tap_tag_ack_key"
        ),
    )
    op.create_table(
        "tap_event",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "tag_id", sa.Integer, sa.ForeignKey("tap_tag.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("undone_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_tap_event_tag_at", "tap_event", ["tag_id", "at"])


def downgrade() -> None:
    op.drop_table("tap_event")
    op.drop_table("tap_tag")
