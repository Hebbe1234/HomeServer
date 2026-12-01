from collections.abc import Iterator
from datetime import UTC, datetime

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def app(database_url: str, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


async def _get(app: FastAPI) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as http:
        return await http.get("/horizon")


async def test_nothing_known_is_empty_and_stale(app: FastAPI) -> None:
    body = (await _get(app)).json()
    assert body["next"] is None
    assert body["items"] == []
    assert body["empty"] is True
    assert body["empty_days"] == 14
    assert body["calendar_stale"] is True


async def test_calendar_keyword_and_birthday(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    event = {
        "id": "1",
        "summary": "Koncert: Symfoniorkestret",
        "start": "2026-12-11T19:30:00+01:00",
        "end": "2026-12-11T22:00:00+01:00",
        "all_day": False,
    }
    repo.upsert_record(Record("gcal", "event_snapshot", "s", {"events": [event]}, NOW))
    repo.add_person("Anna", 12, 5, None, None, NOW)
    session.flush()

    response = await _get(app)
    assert response.status_code == 200
    body = response.json()
    assert body["empty"] is False
    assert body["calendar_stale"] is False
    assert body["next"] == {
        "title": "Anna's birthday",
        "date": "2026-12-05",
        "days_until": 4,
        "source": "birthday",
    }
    assert [i["title"] for i in body["items"]] == ["Anna's birthday", "Koncert: Symfoniorkestret"]
    assert body["items"][1]["days_until"] == 10


def _show(session: Session, title: str, start: datetime, kind: str = "concert") -> str:
    from datetime import timedelta

    from homeserver.sources.whats_on.event import Event, dedupe_key
    from homeserver.sources.whats_on.source import event_payload

    event = Event(kind, title, f"Venue {title}", start, end=start + timedelta(hours=2))
    key = dedupe_key(event)
    Repository(session).upsert_record(Record("whats_on", "event", key, event_payload(event), NOW))
    session.flush()
    return key


async def test_empty_horizon_gets_up_to_three_distinct_future_picks(
    app: FastAPI, session: Session
) -> None:
    from datetime import timedelta

    evening = datetime(2026, 12, 2, 19, 0, tzinfo=UTC)  # 20:00 home time, a free slot
    for i, title in enumerate(["A", "B", "C", "D"]):
        _show(session, title, evening + timedelta(days=i))
    _show(session, "A", evening + timedelta(days=5))  # same title again: not distinct
    _show(session, "Past", NOW - timedelta(days=1))

    body = (await _get(app)).json()
    assert body["empty"] is True
    assert len(body["picks"]) == 3
    titles = [p["title"] for p in body["picks"]]
    assert len(set(titles)) == 3 and "Past" not in titles
    assert all(p["ics_url"] == f"/whats-on/{p['id']}/event.ics" for p in body["picks"])


async def test_no_picks_without_events_or_when_horizon_not_empty(
    app: FastAPI, session: Session
) -> None:
    assert (await _get(app)).json()["picks"] == []
    _show(session, "A", datetime(2026, 12, 2, 19, 0, tzinfo=UTC))
    Repository(session).add_person("Anna", 12, 5, None, None, NOW)
    session.flush()
    body = (await _get(app)).json()
    assert body["empty"] is False
    assert body["picks"] == []


async def test_event_ics_download_and_404(app: FastAPI, session: Session) -> None:
    from homeserver.api.whats_on import get_repo as whats_on_repo

    app.dependency_overrides[whats_on_repo] = lambda: Repository(session)
    key = _show(session, "Jazz, live", datetime(2026, 12, 2, 19, 0, tzinfo=UTC))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as http:
        ok = await http.get(f"/whats-on/{key}/event.ics")
        missing = await http.get("/whats-on/nope/event.ics")
    assert ok.status_code == 200, ok.text
    assert ok.headers["content-type"].startswith("text/calendar")
    assert "SUMMARY:Jazz\\, live\r\n" in ok.text
    assert "DTSTART;TZID=Europe/Copenhagen:20261202T200000\r\n" in ok.text
    assert missing.status_code == 404
