"""Initial schema: records and source_status.

Revision ID: 0001
Revises:
Create Date: 2026-11-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(64), nullable=False),
        sa.Column("external_id", sa.String(255), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("source", "kind", "external_id", name="uq_records_key"),
    )
    op.create_index("ix_records_observed_at", "records", ["observed_at"])
    op.create_table(
        "source_status",
        sa.Column("source", sa.String(64), primary_key=True),
        sa.Column("last_success", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.Text()),
        sa.Column("last_attempt", sa.DateTime(timezone=True)),
    )


def downgrade() -> None:
    op.drop_table("source_status")
    op.drop_index("ix_records_observed_at", table_name="records")
    op.drop_table("records")
