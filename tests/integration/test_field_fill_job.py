from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.field_fill_job import fill_fields
from homeserver.sources.base import Record
from homeserver.store.models import FieldFillRow, SourceRunRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 4, 3, 0, tzinfo=UTC)  # local day 2026-12-04, so yesterday = 12-03
YESTERDAY = date(2026, 12, 3)


def _settings() -> Settings:
    return Settings(database_url="postgresql://u@h/db", home_lat=55.7, home_lon=12.5)


def _garmin(repo: Repository, day: int, hr: int | None) -> None:
    at = datetime(2026, 12, day, 10, tzinfo=UTC)
    payload = {"day": f"2026-12-{day:02d}", "resting_hr": hr, "steps": 100, "sleep_seconds": None}
    repo.upsert_record(Record("garmin", "daily_summary", f"d{day}", payload, at))


def _rows(session: Session) -> dict[tuple[str, str], FieldFillRow]:
    return {(r.source, r.field): r for r in session.scalars(select(FieldFillRow))}


def test_null_resting_hr_gives_zero_of_n(session: Session) -> None:
    repo = Repository(session)
    _garmin(repo, 3, None)
    _garmin(repo, 2, 50)  # not yesterday: ignored
    fill_fields(repo, _settings(), FixedClock(NOW))
    rows = _rows(session)
    hr = rows[("garmin", "resting_hr")]
    assert (hr.day, hr.filled, hr.total) == (YESTERDAY, 0, 1)
    assert (rows[("garmin", "steps")].filled, rows[("garmin", "steps")].total) == (1, 1)
    assert rows[("garmin", "sleep_seconds")].filled == 0


def test_sources_without_rows_write_nothing(session: Session) -> None:
    repo = Repository(session)
    _garmin(repo, 3, 55)
    fill_fields(repo, _settings(), FixedClock(NOW))
    assert {s for s, _ in _rows(session)} == {"garmin"}


def test_idempotent_and_updates(session: Session) -> None:
    repo = Repository(session)
    _garmin(repo, 3, None)
    fill_fields(repo, _settings(), FixedClock(NOW))
    fill_fields(repo, _settings(), FixedClock(NOW))
    assert len(_rows(session)) == 3
    _garmin(repo, 3, 51)  # same external id: record is updated
    fill_fields(repo, _settings(), FixedClock(NOW))
    assert _rows(session)[("garmin", "resting_hr")].filled == 1


def test_run_is_logged(session: Session) -> None:
    repo = Repository(session)
    _garmin(repo, 3, 55)
    n = fill_fields(repo, _settings(), FixedClock(NOW))
    run = session.scalars(select(SourceRunRow).where(SourceRunRow.source == "field_fill")).one()
    assert run.ok and run.records == n == 3
