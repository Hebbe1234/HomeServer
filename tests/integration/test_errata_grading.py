import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.errata import record_claim
from homeserver.errata_grading import RUN_SOURCE, grade_due_claims, make_grading_job
from homeserver.sources.base import Record
from homeserver.store.models import ClaimRow, SourceRunRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 2, 6, 0, tzinfo=UTC)  # 07:00 Copenhagen on the 2nd
DAY = date(2026, 12, 1)
MIDNIGHT = datetime(2026, 11, 30, 23, 0, tzinfo=UTC)  # local midnight of DAY
MADE = datetime(2026, 12, 1, 7, 0, tzinfo=UTC)


def _settings() -> Settings:
    return Settings(database_url="postgresql://u@h/db", home_lat=55.7, home_lon=12.5)


def _grade(session: Session) -> int:
    return grade_due_claims(Repository(session), _settings(), FixedClock(NOW))


def _by_kind(session: Session) -> dict[str, ClaimRow]:
    return {r.kind: r for r in session.scalars(select(ClaimRow))}


def test_job_grades_past_claims_and_is_idempotent(session: Session) -> None:
    repo = Repository(session)
    start, end = datetime(2026, 12, 1, 17, tzinfo=UTC), datetime(2026, 12, 1, 22, tzinfo=UTC)
    record_claim(
        session,
        "sky_tonight",
        DAY,
        {"window_start": start.isoformat(), "window_end": end.isoformat(), "cloud_pct": 10},
        "cloud_cover",
        MADE,
    )
    cheap = MIDNIGHT + timedelta(hours=2)
    record_claim(
        session,
        "cheapest_hours",
        DAY,
        {
            "start": cheap.isoformat(),
            "end": (cheap + timedelta(hours=3)).isoformat(),
            "window_start": cheap.isoformat(),
            "window_end": (cheap + timedelta(hours=3)).isoformat(),
        },
        "price_hourly",
        MADE,
    )
    record_claim(
        session,
        "commute_verdict",
        DAY,
        {"direction": "home_to_work", "minutes": 25},
        "home_to_work",
        MADE,
    )
    # Not yet due: subject date is today.
    record_claim(session, "sky_tonight", date(2026, 12, 2), {}, "cloud_cover", MADE)

    for h in range(5):
        at = start + timedelta(hours=h)
        payload = {"cloud_hours": [{"time": at.isoformat(), "pct": 20.0}]}
        repo.upsert_record(Record("weather", "current", f"w{h}", payload, at))
    for h in range(24):
        at = MIDNIGHT + timedelta(hours=h)
        price = 0.5 if 2 <= h <= 4 else 2.0
        repo.upsert_record(
            Record("electricity", "spot_price", at.isoformat(), {"dkk_per_kwh": price}, at)
        )
    at = MADE + timedelta(hours=1)
    drive = {"direction": "home_to_work", "travel_seconds": 1560}
    repo.upsert_record(Record("commute", "drive_time", "d1", drive, at))
    session.flush()

    assert _grade(session) == 3  # the not-yet-due claim is left alone
    rows = session.scalars(select(ClaimRow).order_by(ClaimRow.id)).all()
    assert [r.outcome for r in rows] == ["hit", "hit", "hit", None]
    assert rows[3].graded_at is None

    before = [(r.outcome, r.detail, r.graded_at) for r in rows]
    assert _grade(session) == 0
    session.expire_all()
    rows = session.scalars(select(ClaimRow).order_by(ClaimRow.id)).all()
    assert [(r.outcome, r.detail, r.graded_at) for r in rows] == before


def test_missing_observations_are_ungradable_not_miss(session: Session) -> None:
    record_claim(session, "commute_verdict", DAY, {"minutes": 25}, "home_to_work", MADE)
    record_claim(session, "sky_tonight", DAY, {"cloud_pct": 10}, "cloud_cover", MADE)
    record_claim(session, "cheapest_hours", DAY, {}, "price_hourly", MADE)
    record_claim(session, "mystery", DAY, {}, "nobody", MADE)
    assert _grade(session) == 4
    assert {r.outcome for r in _by_kind(session).values()} == {"ungradable"}


def test_misses_are_graded(session: Session) -> None:
    repo = Repository(session)
    record_claim(
        session,
        "commute_verdict",
        DAY,
        {"direction": "home_to_work", "minutes": 25},
        "home_to_work",
        MADE,
    )
    drive = {"direction": "home_to_work", "travel_seconds": 3000}
    repo.upsert_record(Record("commute", "drive_time", "d1", drive, MADE))
    _grade(session)
    assert _by_kind(session)["commute_verdict"].outcome == "miss"


def test_job_writes_run_log(session: Session) -> None:
    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    record_claim(session, "mystery", DAY, {}, "nobody", MADE)
    job = make_grading_job(_settings(), open_repo, FixedClock(NOW))

    async def twice() -> None:
        await job()
        await job()

    asyncio.run(twice())
    runs = session.scalars(select(SourceRunRow).where(SourceRunRow.source == RUN_SOURCE)).all()
    assert [(r.ok, r.records) for r in runs] == [(True, 1), (True, 0)]
