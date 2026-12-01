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
