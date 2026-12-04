"""claim: soft claims made by notes, graded later (errata).

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "claim",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("made_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("subject_date", sa.Date, nullable=False),
        sa.Column("value", postgresql.JSONB, nullable=False),
        sa.Column("grader_key", sa.String(64), nullable=False),
        sa.Column("graded_at", sa.DateTime(timezone=True)),
        sa.Column("outcome", sa.String(16)),
        sa.Column("detail", sa.Text),
        sa.UniqueConstraint("kind", "subject_date", "grader_key", name="uq_claim_kind_date_grader"),
    )
    op.create_index("ix_claim_subject_date", "claim", ["subject_date"])


def downgrade() -> None:
    op.drop_index("ix_claim_subject_date", table_name="claim")
    op.drop_table("claim")
