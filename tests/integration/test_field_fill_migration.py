from datetime import date

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from homeserver.store.models import FieldFillRow
from tests.integration.conftest import REPO_ROOT


def test_field_fill_round_trip_and_primary_key(session: Session) -> None:
    day = date(2026, 12, 3)
    session.add(FieldFillRow(source="ok_fuel", field="price", day=day, filled=8, total=10))
    session.flush()
    row = session.get(FieldFillRow, ("ok_fuel", "price", day))
    assert row is not None
    assert (row.filled, row.total) == (8, 10)
    session.add(FieldFillRow(source="ok_fuel", field="price", day=day, filled=1, total=1))
    with pytest.raises(IntegrityError):
        session.flush()


def test_migration_creates_and_drops_field_fill(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    assert "field_fill" in inspect(engine).get_table_names()
    pk = inspect(engine).get_pk_constraint("field_fill")["constrained_columns"]
    assert pk == ["source", "field", "day"]
    try:
        command.downgrade(config, "0026")
        assert "field_fill" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "field_fill" in inspect(engine).get_table_names()
