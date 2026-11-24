from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.commute import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import get_commute
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 24, 15, 0, tzinfo=UTC)  # Tuesday 16:00 Copenhagen


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def app(settings: Settings, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


def drive(session: Session, at: datetime, direction: str, travel: int, delay: int = 0) -> None:
    Repository(session).upsert_record(
        Record(
            "commute",
            "drive_time",
            at.isoformat(),
            {
                "direction": direction,
                "travel_seconds": travel,
                "no_traffic_seconds": travel - delay,
                "delay_seconds": delay,
            },
            at,
        )
    )


def seed(session: Session) -> None:
    # Tuesdays 15:xx Copenhagen (14:xx UTC), work -> home: 1200, 1500, 1800 -> median 1500.
    drive(session, NOW - timedelta(days=14, minutes=10), "work_to_home", 1200)
    drive(session, NOW - timedelta(days=7, minutes=10), "work_to_home", 1800, 300)
    drive(session, NOW - timedelta(minutes=10), "work_to_home", 1500, 100)
    # Wednesday morning, home -> work.
    drive(session, NOW - timedelta(days=6, hours=7), "home_to_work", 900)
    # Older than the default 14-day window.
    drive(session, NOW - timedelta(days=30), "work_to_home", 5000)
    Repository(session).mark_success("commute", NOW - timedelta(minutes=10))
    session.flush()


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


def test_query_none_when_no_data(settings: Settings, session: Session, clock: FixedClock) -> None:
    assert get_commute(Repository(session), settings, clock, 15) is None


def test_query_latest_typical_and_worst(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)

    result = get_commute(Repository(session), settings, clock, 15)

    assert result is not None
    assert [d.direction for d in result.directions] == ["home_to_work", "work_to_home"]
    w2h = result.directions[1]
    assert w2h.latest.travel_seconds == 1500
    assert w2h.latest.delay_seconds == 100
    assert [(b.weekday, b.hour, b.median_travel_seconds, b.samples) for b in w2h.typical] == [
        (1, 15, 1500.0, 3)
    ]
    assert w2h.worst is not None
    assert w2h.worst.travel_seconds == 1800
    assert w2h.worst.observed_at == NOW - timedelta(days=7, minutes=10)
    h2w = result.directions[0]
    assert [(b.weekday, b.hour) for b in h2w.typical] == [(2, 9)]
    assert result.stale is False
    assert result.as_of == NOW - timedelta(minutes=10)


def test_query_marks_stale(settings: Settings, session: Session) -> None:
    seed(session)
    later = FixedClock(NOW + timedelta(days=3))

    result = get_commute(Repository(session), settings, later, 60)

    assert result is not None
    assert result.stale is True


async def test_rest_404_when_empty(app: FastAPI) -> None:
    response = await get(app, "/commute")

    assert response.status_code == 404
    assert response.json() == {"detail": "no commute data yet"}


async def test_rest_returns_data(app: FastAPI, session: Session) -> None:
    seed(session)

    response = await get(app, "/commute?days=15")

    assert response.status_code == 200
    body = response.json()
    assert body["stale"] is False
    w2h = next(d for d in body["directions"] if d["direction"] == "work_to_home")
    assert w2h["latest"]["travel_seconds"] == 1500
    assert w2h["typical"] == [
        {"weekday": 1, "hour": 15, "median_travel_seconds": 1500.0, "samples": 3}
    ]
    assert w2h["worst"]["travel_seconds"] == 1800


async def test_rest_rejects_bad_days(app: FastAPI) -> None:
    assert (await get(app, "/commute?days=0")).status_code == 422
    assert (await get(app, "/commute?days=400")).status_code == 422


@asynccontextmanager
async def connect(app: FastAPI) -> AsyncIterator[ClientSession]:
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")
    async with (
        http,
        app.state.mcp.session_manager.run(),
        streamable_http_client("http://localhost/mcp", http_client=http) as (read, write),
        ClientSession(read, write) as client,
    ):
        await client.initialize()
        yield client


async def test_mcp_matches_rest(app: FastAPI, session: Session) -> None:
    seed(session)
    rest = (await get(app, "/commute?days=15")).json()

    async with connect(app) as client:
        result = await client.call_tool("get_commute", {"days": 15})

    assert result.is_error is False
    assert result.structured_content == rest


async def test_mcp_unavailable_when_empty(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_commute", {})

    assert result.structured_content == {"available": False, "reason": "no commute data yet"}
