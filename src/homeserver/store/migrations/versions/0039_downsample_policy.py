"""Add downsample_policy: per-target keep days, rollup kind and owner approval.

Revision ID: 0039
Revises: 0038
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0039"
down_revision: str | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KEEP_FOREVER = ("records:checkin", "records:garmin", "records:gcal")
HEAVY = (
    "records:network",
    "records:server",
    "records:weather",
    "records:electricity",
    "records:fuel",
    "records:commute",
)


def upgrade() -> None:
    table = op.create_table(
        "downsample_policy",
        sa.Column("target", sa.String(80), primary_key=True),
        sa.Column("keep_days", sa.Integer()),
        sa.Column("rollup", sa.String(16), nullable=False),
        sa.Column("approved", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("rollup IN ('keep_forever', 'daily')", name="ck_downsample_rollup"),
        sa.CheckConstraint(
            "(rollup = 'keep_forever') = (keep_days IS NULL)", name="ck_downsample_keep"
        ),
    )
    op.bulk_insert(
        table,
        [{"target": t, "keep_days": None, "rollup": "keep_forever"} for t in KEEP_FOREVER]
        + [{"target": t, "keep_days": 90, "rollup": "daily"} for t in HEAVY],
    )


def downgrade() -> None:
    op.drop_table("downsample_policy")
