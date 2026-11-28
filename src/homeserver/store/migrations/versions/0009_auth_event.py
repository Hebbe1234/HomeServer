"""Add auth_event: denied requests and sign-in events for the monitoring panel (no secrets).

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "auth_event",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event", sa.String(24), nullable=False),
        sa.Column("client", sa.String(64), nullable=False),
        sa.Column("path", sa.String(128), nullable=True),
        sa.Column("reason", sa.String(128), nullable=True),
        sa.Column("status", sa.Integer(), nullable=True),
        sa.Column("proxied", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_auth_event_at", "auth_event", ["at"])


def downgrade() -> None:
    op.drop_index("ix_auth_event_at", table_name="auth_event")
    op.drop_table("auth_event")
