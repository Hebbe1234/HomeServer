from datetime import UTC, date, datetime, timedelta

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect, select
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.novelty_job import snapshot_novelty
from homeserver.sources.base import Record
from homeserver.store.models import NoveltySnapshotRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.conftest import REPO_ROOT

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)  # Friday; local date 2026-12-04
MONDAY = date(2026, 11, 30)


def _settings() -> Settings:
    return Settings(database_url="postgresql://u@h/db", home_lat=55.7, home_lon=12.5)


def _at(days_ago: int) -> datetime:
    return NOW - timedelta(days=days_ago)


def _event(repo: Repository, title: str, days_ago: int) -> None:
    ext = f"{title}@{days_ago}"
    repo.upsert_record(Record("gcal", "event_history", ext, {"summary": title}, _at(days_ago)))


def _film(repo: Repository, title: str, year: int, days_ago: int) -> None:
    payload = {"title": title, "year": year}
    repo.upsert_record(
        Record("letterboxd", "film_watch", f"{title}{days_ago}", payload, _at(days_ago))
    )


def _book(repo: Repository, authors: list[str], days_ago: int) -> None:
    payload = {"title": "t", "authors": authors}
    repo.upsert_record(Record("storygraph", "book", f"{authors}{days_ago}", payload, _at(days_ago)))


def _rows(session: Session) -> dict[str, NoveltySnapshotRow]:
    return {r.domain: r for r in session.scalars(select(NoveltySnapshotRow))}


def test_snapshot_writes_one_row_per_scored_domain(session: Session) -> None:
    repo = Repository(session)
    for days_ago in (100, 60, 40):
        _event(repo, "Standup", days_ago)
    _event(repo, "standup", 3)  # repeat
    _event(repo, "Dentist", 2)  # new
    _film(repo, "Heat", 1995, 70)
    _film(repo, "Heat", 1995, 5)
    _book(repo, ["Ann Leckie"], 50)  # a domain with only prior history is skipped
    snapshot_novelty(repo, _settings(), FixedClock(NOW))
    rows = _rows(session)
    assert set(rows) == {"calendar", "films"}
    cal = rows["calendar"]
    assert (cal.week_start, cal.new, cal.distinct) == (MONDAY, 1, 2)
    assert cal.index == 0.5
    assert (rows["films"].new, rows["films"].distinct, rows["films"].index) == (0, 1, 0.0)


def test_books_count_each_author_and_activities_use_the_name(session: Session) -> None:
    repo = Repository(session)
    _book(repo, ["Ann Leckie", "Ada Palmer"], 60)
    _book(repo, ["ann leckie", "N. K. Jemisin"], 4)
    repo.upsert_record(Record("garmin", "activity", "1", {"name": "Run"}, _at(80)))
    repo.upsert_record(Record("garmin", "activity", "2", {"name": "Kayak"}, _at(2)))
    snapshot_novelty(repo, _settings(), FixedClock(NOW))
    rows = _rows(session)
    assert (rows["books"].new, rows["books"].distinct) == (1, 2)
    assert (rows["activities"].new, rows["activities"].distinct) == (1, 1)


def test_snapshot_is_idempotent_within_a_week_and_updates(session: Session) -> None:
    repo = Repository(session)
    _event(repo, "Standup", 60)
    _event(repo, "Standup", 3)
    snapshot_novelty(repo, _settings(), FixedClock(NOW))
    _event(repo, "Dentist", 2)
    snapshot_novelty(repo, _settings(), FixedClock(NOW + timedelta(days=1)))
    rows = session.scalars(select(NoveltySnapshotRow)).all()
    assert len(rows) == 1
    assert (rows[0].new, rows[0].distinct) == (1, 2)


def test_no_data_writes_nothing(session: Session) -> None:
    snapshot_novelty(Repository(session), _settings(), FixedClock(NOW))
    assert session.scalars(select(NoveltySnapshotRow)).all() == []


def test_migration_creates_and_drops_novelty_snapshot(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    assert "novelty_snapshot" in inspect(engine).get_table_names()
    pk = inspect(engine).get_pk_constraint("novelty_snapshot")["constrained_columns"]
    assert pk == ["week_start", "domain"]
    try:
        command.downgrade(config, "0027")
        assert "novelty_snapshot" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "novelty_snapshot" in inspect(engine).get_table_names()
