"""Tap timers: a tag can start a timer; its events carry the due time (#1465)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0060"
down_revision: str | None = "0059"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tap_tag", sa.Column("timer_minutes", sa.Integer))
    op.add_column("tap_event", sa.Column("due_at", sa.DateTime(timezone=True)))
    op.drop_constraint("ck_tap_tag_kind", "tap_tag", type_="check")
    op.create_check_constraint(
        "ck_tap_tag_kind", "tap_tag", "action_kind IN ('log', 'ack', 'timer')"
    )
    op.create_check_constraint(
        "ck_tap_tag_timer",
        "tap_tag",
        "action_kind <> 'timer' OR (timer_minutes IS NOT NULL AND timer_minutes > 0)",
    )


def downgrade() -> None:
    op.execute("DELETE FROM tap_tag WHERE action_kind = 'timer'")
    op.drop_constraint("ck_tap_tag_timer", "tap_tag", type_="check")
    op.drop_constraint("ck_tap_tag_kind", "tap_tag", type_="check")
    op.create_check_constraint("ck_tap_tag_kind", "tap_tag", "action_kind IN ('log', 'ack')")
    op.drop_column("tap_event", "due_at")
    op.drop_column("tap_tag", "timer_minutes")
