from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.gap_healer import heal_source
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)  # 13:00 in Copenhagen


class BackfillSource:
    name = "fake"
    interval_minutes = 60
    max_age_minutes = 180

    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[tuple[datetime, datetime]] = []
        self._error = error

    async def fetch(self) -> list[Record]:
        return []

    async def backfill(self, start: datetime, end: datetime) -> list[Record]:
        self.calls.append((start, end))
        if self._error:
            raise self._error
        out, t = [], start
        while t < end:
            out.append(Record("fake", "x", t.isoformat(), {"v": 1}, t))
            t += timedelta(hours=6)
        return out


class NoBackfill:
    name = "plain"
    interval_minutes = 60
    max_age_minutes = 180

    async def fetch(self) -> list[Record]:
        return []


class Opener:
    def __init__(self, session: Session) -> None:
        self._session = session

    def __call__(self) -> "Opener":
        return self

    def __enter__(self) -> Repository:
        return Repository(self._session)

    def __exit__(self, *exc: object) -> None:
        return None


def settings(database_url: str, days: int = 7) -> Settings:
    return Settings(
        database_url=database_url, home_lat=55.68, home_lon=12.57, gap_backfill_days=days
    )


def seed(repo: Repository, name: str, skip_day: int) -> None:
    """Hourly ok runs from Dec 4 to now, except on the local day Dec `skip_day`."""
    t = datetime(2026, 12, 4, 0, 0, tzinfo=UTC)
    while t < NOW:
        if (t + timedelta(hours=1)).day != skip_day:  # local day (UTC+1)
            repo.add_run(name, t, True, 1, None)
        t += timedelta(hours=1)


async def test_heals_missing_day_and_is_idempotent(session: Session, database_url: str) -> None:
    repo = Repository(session)
    seed(repo, "fake", skip_day=7)
    session.commit()
    source = BackfillSource()
    clock = FixedClock(NOW)

    assert await heal_source(source, Opener(session), settings(database_url), clock) == 1
    assert len(source.calls) == 1
    start, end = source.calls[0]
    assert start == datetime(2026, 12, 6, 23, 0, tzinfo=UTC)  # local midnight Dec 7
    assert end == datetime(2026, 12, 7, 23, 0, tzinfo=UTC)
    assert len(repo.list_records("fake", "x")) == 4
    runs = [r for r in repo.list_runs("fake", NOW - timedelta(days=9)) if r.backfill]
    assert len(runs) == 1 and runs[0].ok and runs[0].started_at == start

    assert await heal_source(source, Opener(session), settings(database_url), clock) == 0
    assert len(source.calls) == 1  # nothing left to heal: no second request


async def test_failure_is_recorded_not_raised(session: Session, database_url: str) -> None:
    repo = Repository(session)
    seed(repo, "fake", skip_day=7)
    session.commit()
    source = BackfillSource(error=RuntimeError("api down"))

    assert await heal_source(source, Opener(session), settings(database_url), FixedClock(NOW)) == 0
    failed = [r for r in repo.list_runs("fake", NOW - timedelta(days=9)) if r.backfill]
    assert len(failed) == 1 and not failed[0].ok and failed[0].error == "api down"
    assert repo.list_records("fake", "x") == []


async def test_skips_sources_without_backfill_and_permanent_ones(
    session: Session, database_url: str
) -> None:
    repo = Repository(session)
    seed(repo, "plain", skip_day=7)
    seed(repo, "weather", skip_day=7)
    session.commit()
    cfg, clock = settings(database_url), FixedClock(NOW)

    assert await heal_source(NoBackfill(), Opener(session), cfg, clock) == 0

    permanent = BackfillSource()
    permanent.name = "weather"  # observe-only: its past cannot be fetched again
    assert await heal_source(permanent, Opener(session), cfg, clock) == 0
    assert permanent.calls == []
