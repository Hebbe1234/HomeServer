"""Add recipe and meal_plan for the meal planner.

Revision ID: 0056
Revises: 0055
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0056"
down_revision: str | None = "0055"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "recipe",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("servings", sa.Integer, nullable=False),
        sa.Column("ingredients", JSONB, nullable=False),
        sa.Column("notes", sa.Text, nullable=False, server_default=""),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_table(
        "meal_plan",
        sa.Column("day", sa.Date, primary_key=True),
        sa.Column("recipe_id", sa.Integer, sa.ForeignKey("recipe.id", ondelete="SET NULL")),
        sa.Column("free_text", sa.Text),
        sa.CheckConstraint(
            "recipe_id IS NOT NULL OR free_text IS NOT NULL", name="ck_meal_plan_set"
        ),
    )
    op.create_index("ix_meal_plan_recipe_id", "meal_plan", ["recipe_id"])


def downgrade() -> None:
    op.drop_table("meal_plan")
    op.drop_table("recipe")
