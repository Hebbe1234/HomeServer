"""Add search_index: one row per searchable thing, with a Danish full-text vector.

Needs the `unaccent` and `pg_trgm` contrib extensions (shipped with the postgres:16 image).
`unaccent()` is only STABLE, so the generated column goes through an IMMUTABLE wrapper.

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import TSVECTOR

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute(
        "CREATE FUNCTION immutable_unaccent(text) RETURNS text "
        "LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT "
        "AS $$ SELECT public.unaccent('public.unaccent'::regdictionary, $1) $$"
    )
    op.create_table(
        "search_index",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("ref", sa.String(255), nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("body", sa.Text, nullable=False, server_default=""),
        sa.Column("day", sa.Date),
        sa.Column("url_hint", sa.Text),
        sa.Column(
            "tsv",
            TSVECTOR,
            sa.Computed(
                "to_tsvector('danish', immutable_unaccent(title || ' ' || body))", persisted=True
            ),
        ),
        sa.UniqueConstraint("source", "ref", name="uq_search_index_key"),
    )
    op.create_index("ix_search_index_tsv", "search_index", ["tsv"], postgresql_using="gin")
    op.create_index(
        "ix_search_index_title_trgm",
        "search_index",
        ["title"],
        postgresql_using="gin",
        postgresql_ops={"title": "gin_trgm_ops"},
    )


def downgrade() -> None:
    op.drop_table("search_index")
    op.execute("DROP FUNCTION immutable_unaccent(text)")
    # The extensions stay: other objects may use them, and CREATE ... IF NOT EXISTS is idempotent.
