from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect
from sqlalchemy.orm import Session

from homeserver.store.repo import Repository
from tests.integration.conftest import REPO_ROOT

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def test_keep_silences_for_ninety_days(session: Session) -> None:
    repo = Repository(session)
    repo.set_series_answer("gym", "keep", NOW)
    assert repo.list_series_answers() == {"gym": ("keep", NOW, NOW + timedelta(days=90))}
    assert repo.series_silenced_until() == {"gym": NOW + timedelta(days=90)}


def test_answers_overwrite_and_all_silence(session: Session) -> None:
    repo = Repository(session)
    repo.set_series_answer("gym", "keep", NOW)
    later = NOW + timedelta(days=100)
    repo.set_series_answer("gym", "end", later)
    repo.set_series_answer("yoga", "fortnightly", NOW)
    got = repo.list_series_answers()
    assert got["gym"] == ("end", later, later + timedelta(days=90))
    assert got["yoga"][0] == "fortnightly"


def test_rejects_unknown_answer(session: Session) -> None:
    with pytest.raises(ValueError):
        Repository(session).set_series_answer("gym", "maybe", NOW)


def test_migration_creates_and_drops_series_answer(engine: Engine, database_url: str) -> None:
    cols = {c["name"] for c in inspect(engine).get_columns("series_answer")}
    assert cols == {"series_id", "answer", "answered_at", "silenced_until"}
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    command.downgrade(config, "0046")
    try:
        assert "series_answer" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "series_answer" in inspect(engine).get_table_names()
