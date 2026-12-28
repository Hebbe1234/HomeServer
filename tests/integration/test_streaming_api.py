from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.streaming import ATTRIBUTION, get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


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


def seed(session: Session, since: str = "2026-12-02") -> None:
    repo = Repository(session)
    repo.upsert_record(
        Record("letterboxd", "film_watchlist", "w:a", {"title": "Alpha", "link": "uri-a"}, NOW)
    )
    repo.upsert_record(
        Record(
            "streaming",
            "film_streaming",
            "uri-a",
            {
                "title": "Alpha",
                "year": 2020,
                "tmdb_id": 1,
                "genres": ["Comedy"],
                "providers": [{"id": 8, "name": "Netflix"}],
                "my_services": ["Netflix"],
                "available_since": since,
            },
            NOW,
        )
    )
    repo.mark_success("streaming", NOW - timedelta(hours=2))
    session.flush()


async def test_streaming_now_lists_films_with_attribution(app: FastAPI, session: Session) -> None:
    seed(session)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as c:
        r = await c.get("/streaming/now")

    assert r.status_code == 200
    body = r.json()
    assert body["films"] == [
        {
            "title": "Alpha",
            "year": 2020,
            "link": "uri-a",
            "available_since": "2026-12-02",
            "services": ["Netflix"],
            "tmdb_id": 1,
            "genres": ["Comedy"],
            "watch": [
                {
                    "service": "Netflix",
                    "url": "https://www.netflix.com/search?q=Alpha",
                    "direct": False,
                }
            ],
        }
    ]
    assert body["attribution"] == ATTRIBUTION
    assert "JustWatch" in ATTRIBUTION and "TMDB" in ATTRIBUTION
    assert body["stale"] is False


async def test_streaming_now_empty_list_when_nothing_new(app: FastAPI, session: Session) -> None:
    seed(session, since="2026-01-01")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as c:
        r = await c.get("/streaming/now")

    assert r.status_code == 200
    assert r.json()["films"] == []


async def test_streaming_now_marks_old_run_stale(app: FastAPI, session: Session) -> None:
    seed(session)
    Repository(session).mark_success("streaming", NOW - timedelta(days=5))
    session.flush()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as c:
        r = await c.get("/streaming/now")

    assert r.json()["stale"] is True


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


async def test_mcp_film_night_includes_now_streaming(app: FastAPI, session: Session) -> None:
    seed(session)
    async with connect(app) as client:
        result = await client.call_tool("get_film_night", {})

    assert result.is_error is False
    assert result.structured_content is not None
    streaming = result.structured_content["now_streaming"]
    assert streaming["films"][0]["title"] == "Alpha"
    assert streaming["attribution"] == ATTRIBUTION


async def test_mcp_film_night_omits_now_streaming_when_empty(
    app: FastAPI, session: Session
) -> None:
    seed(session, since="2026-01-01")
    async with connect(app) as client:
        result = await client.call_tool("get_film_night", {})

    assert result.structured_content is not None
    assert "now_streaming" not in result.structured_content
