"""Add admin_audit (who/when/action/issue/previous labels for the Admin write actions).

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "admin_audit",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor", sa.String(64), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("issue_number", sa.Integer(), nullable=False),
        sa.Column("previous_labels", JSONB(), nullable=False),
        sa.Column("previous_state", sa.String(16), nullable=False, server_default="open"),
        sa.Column("undone_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_admin_audit_issue_number", "admin_audit", ["issue_number"])


def downgrade() -> None:
    op.drop_index("ix_admin_audit_issue_number", table_name="admin_audit")
    op.drop_table("admin_audit")
