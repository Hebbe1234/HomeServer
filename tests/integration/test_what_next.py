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


async def test_rest_returns_profile_and_request(app: FastAPI, session: Session) -> None:
    seed(session)

    response = await get(app, "/what-next?kind=film&minutes=90&mood=cosy")

    assert response.status_code == 200
    body = response.json()
    assert body["request"] == {"minutes": 90, "mood": "cosy"}
    assert body["profile"]["kind"] == "film"
    assert [f["title"] for f in body["profile"]["favourites"]] == ["Alpha", "Delta"]
    assert "3 titles" in body["guidance"]
    assert "watched" in body["guidance"]


async def test_rest_defaults_to_film_without_data(app: FastAPI) -> None:
    response = await get(app, "/what-next")

    assert response.status_code == 200
    body = response.json()
    assert body["request"] == {"minutes": None, "mood": None}
    assert body["profile"]["watched"] == []


async def test_rest_book(app: FastAPI) -> None:
    response = await get(app, "/what-next?kind=book")

    assert response.status_code == 200
    assert response.json()["profile"]["kind"] == "book"


async def test_rest_rejects_bad_kind_and_minutes(app: FastAPI) -> None:
    assert (await get(app, "/what-next?kind=game")).status_code == 422
    assert (await get(app, "/what-next?minutes=0")).status_code == 422


async def test_mcp_lists_tool_read_only(app: FastAPI) -> None:
    async with connect(app) as client:
        tools = await client.list_tools()

    tool = next(t for t in tools.tools if t.name == "what_next")
    assert tool.annotations is not None and tool.annotations.read_only_hint is True


async def test_mcp_matches_rest(app: FastAPI, session: Session) -> None:
    seed(session)
    rest = (await get(app, "/what-next?kind=film&minutes=90&mood=cosy")).json()

    async with connect(app) as client:
        result = await client.call_tool(
            "what_next", {"kind": "film", "minutes": 90, "mood": "cosy"}
        )

    assert result.is_error is False
    assert result.structured_content == rest


async def test_mcp_bad_kind_is_error(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("what_next", {"kind": "game"})

    assert result.is_error is True
