from datetime import UTC, date, datetime, timedelta

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect, select
from sqlalchemy.orm import Session

from homeserver.api.pet import build_pet_out
from homeserver.box_pet_job import store_box_pet_day
from homeserver.core.config import Settings
from homeserver.sources.base import Record
from homeserver.store.models import BoxPetDayRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.conftest import REPO_ROOT

NOW = datetime(2026, 12, 4, 21, 55, tzinfo=UTC)  # 22:55 local (CET), local date 2026-12-04
TODAY = date(2026, 12, 4)


def _settings() -> Settings:
    return Settings(database_url="postgresql://u@h/db", home_lat=55.7, home_lon=12.5)


def _metrics(session: Session, backup_minutes: float = 60.0) -> None:
    payload = {
        "disks": [{"path": "/", "total_bytes": 100, "used_bytes": 40, "free_bytes": 60}],
        "memory": {"total_bytes": 100, "available_bytes": 50},
        "load": {"load1": 0.01, "load5": 0.01, "load15": 0.01},
        "backup_age_minutes": backup_minutes,
    }
    Repository(session).upsert_record(
        Record("server", "metrics", "m", payload, NOW - timedelta(minutes=1))
    )
    session.commit()


def _rows(session: Session) -> list[BoxPetDayRow]:
    return list(session.scalars(select(BoxPetDayRow)))


def test_migration_creates_and_drops_box_pet_day(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    cols = {c["name"] for c in inspect(engine).get_columns("box_pet_day")}
    assert cols == {"day", "mood", "cause", "healthy"}
    try:
        command.downgrade(config, "0051")
        assert "box_pet_day" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "box_pet_day" in inspect(engine).get_table_names()


def test_job_is_idempotent_and_updates_the_row(session: Session) -> None:
    _metrics(session)
    repo = Repository(session)
    clock = FixedClock(NOW)
    store_box_pet_day(repo, _settings(), clock, [])
    store_box_pet_day(repo, _settings(), clock, [])
    session.commit()
    assert [(r.day, r.mood, r.healthy) for r in _rows(session)] == [(TODAY, "happy", True)]
    assert _rows(session)[0].cause is None

    _metrics(session, backup_minutes=72 * 60.0)
    store_box_pet_day(repo, _settings(), clock, [])
    session.commit()
    rows = _rows(session)
    assert len(rows) == 1
    assert (rows[0].mood, rows[0].healthy, rows[0].cause) == (
        "hungry",
        False,
        "hungry: backup 3 days old",
    )


def test_missing_data_is_unknown_and_not_healthy(session: Session) -> None:
    store_box_pet_day(Repository(session), _settings(), FixedClock(NOW), [])
    session.commit()
    [row] = _rows(session)
    assert (row.mood, row.healthy) == ("unknown", False)


def test_pet_payload_carries_streak_and_accessories(session: Session) -> None:
    _metrics(session)
    for i in range(1, 4):
        session.add(
            BoxPetDayRow(day=TODAY - timedelta(days=i), mood="happy", cause=None, healthy=True)
        )
    session.add(BoxPetDayRow(day=TODAY - timedelta(days=4), mood="dirty", cause="x", healthy=False))
    for i in range(5, 15):
        session.add(
            BoxPetDayRow(day=TODAY - timedelta(days=i), mood="happy", cause=None, healthy=True)
        )
    session.commit()
    out = build_pet_out(Repository(session), _settings(), FixedClock(NOW), [])
    assert (out.streak, out.longest_streak, out.accessories) == (3, 10, ["scarf"])
