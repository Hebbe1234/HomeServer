from datetime import UTC, datetime

import respx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from homeserver.sources.base import run_source
from homeserver.sources.space_weather.client import KP_URL
from homeserver.sources.space_weather.source import SpaceWeatherSource
from homeserver.store.models import RecordRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

T1 = datetime(2026, 11, 30, 1, 0, tzinfo=UTC)
T2 = datetime(2026, 11, 30, 4, 0, tzinfo=UTC)


def _rows(status: str) -> list[object]:
    return [
        ["time_tag", "kp", "observed", "noaa_scale"],
        ["2026-11-30 00:00:00", "2.33", "observed", None],
        ["2026-11-30 03:00:00", "4.00", status, None],
    ]


def _count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(RecordRow)) or 0


async def test_run_stores_slots_and_a_later_run_updates_them(session: Session) -> None:
    repo = Repository(session)
    source = SpaceWeatherSource(180, 540)
    with respx.mock:
        respx.get(KP_URL).respond(json=_rows("predicted"))
        await run_source(source, repo, FixedClock(T1))
        assert _count(session) == 2
        respx.get(KP_URL).respond(json=_rows("observed"))
        await run_source(source, repo, FixedClock(T2))

    assert _count(session) == 2
    latest = repo.latest_record("space_weather", "kp")
    assert latest is not None
    assert latest.payload["status"] == "observed"
    status = repo.get_status("space_weather")
    assert status is not None and status.last_success == T2


async def test_bad_payload_keeps_old_data_and_records_the_error(session: Session) -> None:
    repo = Repository(session)
    source = SpaceWeatherSource(180, 540)
    with respx.mock:
        respx.get(KP_URL).respond(json=_rows("observed"))
        await run_source(source, repo, FixedClock(T1))
        respx.get(KP_URL).respond(json=[])
        await run_source(source, repo, FixedClock(T2))

    assert _count(session) == 2
    status = repo.get_status("space_weather")
    assert status is not None
    assert status.last_success == T1
    assert status.last_error is not None
