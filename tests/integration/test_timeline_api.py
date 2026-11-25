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

NOW = datetime(2026, 11, 25, 10, 0, tzinfo=UTC)


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


async def get(app: FastAPI, params: dict[str, str] | None = None) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/timeline", params=params)


def weather(session: Session, at: datetime, code: int = 73) -> None:
    Repository(session).upsert_record(
        Record(
            "weather",
            "current",
            at.isoformat(),
            {"temperature_c": -1.0, "weather_code": code, "wind_speed_kmh": 2.0},
            at,
        )
    )


async def test_defaults_cover_last_seven_days(app: FastAPI, session: Session) -> None:
    weather(session, datetime(2026, 11, 19, 9, 0, tzinfo=UTC))  # 6 days ago: in
    weather(session, datetime(2026, 11, 17, 9, 0, tzinfo=UTC))  # 8 days ago: out

    response = await get(app)

    assert response.status_code == 200
    body = response.json()
    assert body["from"] == "2026-11-19"
    assert body["to"] == "2026-11-25"
    assert [e["source"] for e in body["events"]] == ["weather"]
    assert body["events"][0]["title"] == "Snow"
    assert body["truncated"] is False
    assert "calendar" in body["sources_missing"]
    assert "weather" not in body["sources_missing"]


async def test_filters_by_sources_and_range(app: FastAPI, session: Session) -> None:
    weather(session, datetime(2026, 11, 10, 9, 0, tzinfo=UTC))

    body = (
        await get(app, {"from": "2026-11-10", "to": "2026-11-10", "sources": "weather,calendar"})
    ).json()

    assert len(body["events"]) == 1
    assert body["sources_missing"] == ["calendar"]
    only = (await get(app, {"from": "2026-11-10", "to": "2026-11-10", "sources": "garmin"})).json()
    assert only["events"] == []
    assert only["sources_missing"] == ["garmin"]


async def test_truncated_flag_when_limit_hit(app: FastAPI, session: Session) -> None:
    for day in (10, 11, 12):
        weather(session, datetime(2026, 11, day, 9, 0, tzinfo=UTC))

    body = (await get(app, {"from": "2026-11-10", "to": "2026-11-12", "limit": "2"})).json()

    assert len(body["events"]) == 2
    assert body["truncated"] is True


@pytest.mark.parametrize(
    "params",
    [
        {"sources": "bogus"},
        {"from": "2026-11-25", "to": "2026-11-24"},
        {"from": "2026-01-01", "to": "2026-11-25"},
        {"from": "nope"},
    ],
)
async def test_bad_input_is_422(app: FastAPI, params: dict[str, str]) -> None:
    assert (await get(app, params)).status_code == 422


async def test_limit_is_clamped(app: FastAPI, session: Session) -> None:
    for day in (10, 11):
        weather(session, datetime(2026, 11, day, 9, 0, tzinfo=UTC))

    zero = (await get(app, {"from": "2026-11-10", "to": "2026-11-11", "limit": "0"})).json()
    huge = (await get(app, {"from": "2026-11-10", "to": "2026-11-11", "limit": "99999"})).json()

    assert len(zero["events"]) == 1
    assert len(huge["events"]) == 2


async def test_max_range_is_92_days(app: FastAPI) -> None:
    ok = await get(app, {"from": "2026-08-25", "to": "2026-11-24"})  # 92 days inclusive
    too_long = await get(app, {"from": "2026-08-24", "to": "2026-11-24"})

    assert ok.status_code == 200
    assert too_long.status_code == 422


async def find(app: FastAPI, params: dict[str, str]) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/timeline/find-days", params=params)


async def test_find_days_last_snow_with_that_days_events(app: FastAPI, session: Session) -> None:
    weather(session, datetime(2026, 11, 3, 9, 0, tzinfo=UTC), 73)
    weather(session, datetime(2026, 11, 14, 9, 0, tzinfo=UTC), 75)
    weather(session, datetime(2026, 11, 20, 9, 0, tzinfo=UTC), 0)
    repo = Repository(session)
    repo.upsert_record(
        Record(
            "todoist",
            "task_completed",
            "1@x",
            {"id": "1", "content": "Shovel the path"},
            datetime(2026, 11, 14, 11, 0, tzinfo=UTC),
        )
    )

    response = await find(app, {"condition": "snow"})

    assert response.status_code == 200
    body = response.json()
    assert [d["day"] for d in body["days"]] == ["2026-11-14", "2026-11-03"]
    assert {e["title"] for e in body["days"][0]["events"]} >= {"Heavy snow", "Shovel the path"}
    assert body["truncated"] is False


async def test_find_days_unknown_condition_lists_valid_values(app: FastAPI) -> None:
    response = await find(app, {"condition": "hail"})

    assert response.status_code == 422
    for name in ("snow", "rain", "frost", "clear", "activity", "poor_sleep", "library_due"):
        assert name in response.json()["detail"]


async def test_find_days_requires_condition(app: FastAPI) -> None:
    assert (await find(app, {})).status_code == 422
