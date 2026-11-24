from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import get_films
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

TZ = ZoneInfo("Europe/Copenhagen")
NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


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


def film(session: Session, guid: str, title: str, watched: date, rating: float | None) -> None:
    at = datetime.combine(watched, time(12, 0), tzinfo=TZ).astimezone(UTC)
    Repository(session).upsert_record(
        Record(
            "letterboxd",
            "film_watch",
            guid,
            {
                "title": title,
                "year": 2020,
                "rating": rating,
                "rewatch": False,
                "tmdb_id": 1,
                "link": f"https://letterboxd.com/u/film/{guid}/",
                "review_text": None,
            },
            at,
        )
    )


def seed(session: Session) -> None:
    film(session, "a", "Alpha", date(2026, 11, 23), 4.0)
    film(session, "b", "Bravo", date(2026, 11, 2), None)
    film(session, "c", "Charlie", date(2026, 10, 20), 3.0)
    film(session, "d", "Delta", date(2026, 1, 5), 5.0)  # this year, outside the 90-day window
    film(session, "e", "Echo", date(2025, 12, 31), 1.0)  # last year
    Repository(session).mark_success("letterboxd", NOW - timedelta(hours=1))
    session.flush()


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


def test_query_none_when_no_data(settings: Settings, session: Session, clock: FixedClock) -> None:
    assert get_films(Repository(session), settings, clock, 90) is None


def test_query_orders_counts_and_averages(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)

    result = get_films(Repository(session), settings, clock, 90)

    assert result is not None
    assert [f.title for f in result.films] == ["Alpha", "Bravo", "Charlie"]
    assert result.films[0].watched == date(2026, 11, 23)
    assert result.films[1].rating is None
    assert result.average_rating == 3.5  # unrated ignored
    assert {m.month: m.count for m in result.monthly_counts} == {1: 1, 10: 1, 11: 2}
    assert result.year == 2026
    assert result.stale is False
    assert result.as_of == NOW - timedelta(hours=1)


def test_query_window_limits_films_but_not_counts(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)

    result = get_films(Repository(session), settings, clock, 10)

    assert result is not None
    assert [f.title for f in result.films] == ["Alpha"]
    assert result.average_rating == 4.0
    assert sum(m.count for m in result.monthly_counts) == 4


def test_query_average_none_when_nothing_rated(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    film(session, "x", "X", date(2026, 11, 20), None)
    session.flush()

    result = get_films(Repository(session), settings, clock, 90)

    assert result is not None
    assert result.average_rating is None


def test_query_stale(settings: Settings, session: Session) -> None:
    seed(session)

    result = get_films(Repository(session), settings, FixedClock(NOW + timedelta(days=3)), 90)

    assert result is not None
    assert result.stale is True


async def test_rest_404_when_empty(app: FastAPI) -> None:
    response = await get(app, "/films")

    assert response.status_code == 404
    assert response.json() == {"detail": "no film data yet"}


async def test_rest_returns_data(app: FastAPI, session: Session) -> None:
    seed(session)

    response = await get(app, "/films?days=90")

    assert response.status_code == 200
    body = response.json()
    assert body["films"][0] == {
        "title": "Alpha",
        "year": 2020,
        "rating": 4.0,
        "rewatch": False,
        "watched": "2026-11-23",
        "link": "https://letterboxd.com/u/film/a/",
    }
    assert body["average_rating"] == 3.5
    assert {"month": 11, "count": 2} in body["monthly_counts"]
    assert body["year"] == 2026


async def test_rest_rejects_bad_days(app: FastAPI) -> None:
    assert (await get(app, "/films?days=0")).status_code == 422
    assert (await get(app, "/films?days=4000")).status_code == 422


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
    rest = (await get(app, "/films?days=90")).json()

    async with connect(app) as client:
        result = await client.call_tool("list_films", {"days": 90})

    assert result.is_error is False
    assert result.structured_content == rest


async def test_mcp_unavailable_when_empty(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("list_films", {})

    assert result.structured_content == {"available": False, "reason": "no film data yet"}
