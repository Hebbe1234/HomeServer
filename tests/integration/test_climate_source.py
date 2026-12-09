from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

import respx
from sqlalchemy.orm import Session

from homeserver.sources.base import run_source
from homeserver.sources.climate.client import ARCHIVE_URL
from homeserver.sources.climate.source import ClimateSource
from homeserver.store.repo import Repository

NOW = datetime(2026, 12, 9, 12, tzinfo=UTC)


def _body(start: int, end: int) -> dict[str, object]:
    days = [
        date(start, 1, 1) + timedelta(d)
        for d in range((date(end, 12, 31) - date(start, 1, 1)).days + 1)
    ]
    return {
        "daily": {
            "time": [d.isoformat() for d in days],
            "temperature_2m_mean": [float(d.month) for d in days],
            "precipitation_sum": [0.5] * len(days),
        }
    }


def _source(session: Session, now: datetime = NOW) -> ClimateSource:
    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    return ClimateSource(
        57.05, 9.92, "Europe/Copenhagen", (2018, 2019), 1440, 576000, open_repo, lambda: now
    )


class _Clock:
    def __init__(self, at: datetime) -> None:
        self.at = at

    def now(self) -> datetime:
        return self.at


async def test_first_run_stores_every_day_in_one_request(session: Session) -> None:
    repo = Repository(session)
    with respx.mock:
        route = respx.get(ARCHIVE_URL).respond(json=_body(2018, 2019))
        assert await run_source(_source(session), repo, _Clock(NOW)) is True
    assert route.call_count == 1
    assert repo.climate_coverage() == (date(2018, 1, 1), date(2019, 12, 31))
    assert len(repo.list_climate_days(date(2018, 1, 1), date(2019, 12, 31))) == 730


async def test_later_runs_do_nothing_until_a_year_has_passed(session: Session) -> None:
    repo = Repository(session)
    with respx.mock:
        route = respx.get(ARCHIVE_URL).respond(json=_body(2018, 2019))
        await run_source(_source(session), repo, _Clock(NOW))
        await run_source(_source(session, NOW + timedelta(days=364)), repo, _Clock(NOW))
        assert route.call_count == 1
        await run_source(_source(session, NOW + timedelta(days=366)), repo, _Clock(NOW))
        assert route.call_count == 2


async def test_changed_base_years_refetch(session: Session) -> None:
    repo = Repository(session)
    with respx.mock:
        route = respx.get(ARCHIVE_URL).respond(json=_body(2018, 2019))
        await run_source(_source(session), repo, _Clock(NOW))
        respx.get(ARCHIVE_URL).respond(json=_body(2015, 2019))
        wider = _source(session)
        wider._years = (2015, 2019)
        await run_source(wider, repo, _Clock(NOW))
    assert route.call_count == 2
    assert repo.climate_coverage() == (date(2015, 1, 1), date(2019, 12, 31))


async def test_failure_leaves_status_stale_and_retries(session: Session) -> None:
    repo = Repository(session)
    with respx.mock:
        respx.get(ARCHIVE_URL).respond(status_code=503)
        assert await run_source(_source(session), repo, _Clock(NOW)) is False
    status = repo.get_status("climate")
    assert status is not None and status.last_success is None
    assert status.last_error is not None and "503" in status.last_error
    assert repo.climate_coverage() is None
    with respx.mock:
        respx.get(ARCHIVE_URL).respond(json=_body(2018, 2019))
        assert await run_source(_source(session), repo, _Clock(NOW)) is True


def test_upsert_is_idempotent_and_overwrites(session: Session) -> None:
    repo = Repository(session)
    repo.upsert_climate_days([(date(2000, 1, 1), 1.0, 2.0), (date(2000, 1, 2), None, 0.0)])
    repo.upsert_climate_days([(date(2000, 1, 1), 3.0, 4.0), (date(2000, 1, 2), None, 0.0)])
    assert repo.list_climate_days(date(2000, 1, 1), date(2000, 1, 31)) == [
        (date(2000, 1, 1), 3.0, 4.0),
        (date(2000, 1, 2), None, 0.0),
    ]
