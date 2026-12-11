from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.shelf_trim import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import get_shelf_trim
from homeserver.shelf_trim import GB
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
OLD = (NOW - timedelta(days=500)).isoformat()


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(
        database_url=database_url, home_lat=55.68, home_lon=12.57, shelf_trim_protect_tag_ids="7, 9"
    )


@pytest.fixture
def app(settings: Settings, session: Session) -> Iterator[FastAPI]:
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


def inventory(
    session: Session, key: str, title: str, gb: int, tmdb: int | None = None, tags: Any = ()
) -> None:
    Repository(session).upsert_record(
        Record(
            "arr",
            "inventory",
            key,
            {
                "service": key.split(":")[0],
                "title": title,
                "size_bytes": gb * GB,
                "added": OLD,
                "tags": list(tags),
                "tmdb_id": tmdb,
                "imdb_id": None,
                "tvdb_id": None,
            },
            NOW,
        )
    )


def jellyfin(session: Session, title: str, tmdb: int, played: bool, days_ago: int | None) -> None:
    last = (NOW - timedelta(days=days_ago)).isoformat() if days_ago is not None else None
    Repository(session).upsert_record(
        Record(
            "jellyfin",
            "film",
            f"jellyfin:{tmdb}",
            {
                "title": title,
                "year": 2020,
                "tmdb_id": tmdb,
                "imdb_id": None,
                "played": played,
                "last_played": last,
            },
            NOW,
        )
    )


def seed(session: Session) -> None:
    inventory(session, "radarr:1", "Big Never", 40, tmdb=1)
    inventory(session, "radarr:2", "Loved", 20, tmdb=2)
    inventory(session, "radarr:3", "Protected", 90, tmdb=3, tags=[7])
    inventory(session, "radarr:4", "Watchlisted", 30, tmdb=4)
    inventory(session, "sonarr:5", "Some Show", 15)
    jellyfin(session, "Big Never", 1, False, None)
    jellyfin(session, "Loved", 2, True, 5)
    jellyfin(session, "Protected", 3, False, None)
    jellyfin(session, "Watchlisted", 4, False, None)
    Repository(session).upsert_record(
        Record(
            "letterboxd",
            "film_watch",
            "w1",
            {"title": "Loved", "year": 2020, "rating": 5.0, "tmdb_id": 2},
            NOW - timedelta(days=5),
        )
    )
    Repository(session).upsert_record(
        Record(
            "letterboxd",
            "film_watchlist",
            "wl1",
            {"title": "Watchlisted", "year": 2020, "link": "x"},
            NOW,
        )
    )
    Repository(session).mark_success("arr", NOW - timedelta(minutes=10))
    session.flush()


def test_none_without_inventory(settings: Settings, session: Session) -> None:
    assert get_shelf_trim(Repository(session), settings, FixedClock(NOW)) is None


def test_joins_sources_and_excludes_protected_and_loved(
    settings: Settings, session: Session
) -> None:
    seed(session)
    r = get_shelf_trim(Repository(session), settings, FixedClock(NOW))
    assert r is not None
    names = [c.title for c in r.trim.candidates]
    assert names == ["Big Never", "Some Show", "Watchlisted"]
    assert "Loved" not in names and "Protected" not in names
    assert r.trim.candidates[0].reason.startswith("never played")
    assert r.stale is False


def test_optional_progress_marks_an_abandoned_start(settings: Settings, session: Session) -> None:
    inventory(session, "radarr:1", "Half", 50, tmdb=1)
    inventory(session, "radarr:2", "Never", 5, tmdb=2)
    jellyfin(session, "Half", 1, False, 300)
    jellyfin(session, "Never", 2, False, None)
    r = get_shelf_trim(Repository(session), settings, FixedClock(NOW), progress={"radarr:1": 0.5})
    assert r is not None
    assert r.trim.candidates[0].title == "Half"
    assert "abandoned at 50%" in r.trim.candidates[0].reason


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


async def test_rest_404_when_empty(app: FastAPI) -> None:
    assert (await get(app, "/shelf-trim")).status_code == 404


async def test_rest_returns_candidates(app: FastAPI, session: Session) -> None:
    seed(session)
    response = await get(app, "/shelf-trim")
    assert response.status_code == 200
    body = response.json()
    assert body["candidates"][0]["title"] == "Big Never"
    assert body["candidates"][0]["size_gb"] == 40.0
    assert body["freed_gb"] == sum(c["size_gb"] for c in body["candidates"])
    assert body["stale"] is False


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
    rest: dict[str, Any] = (await get(app, "/shelf-trim")).json()
    async with connect(app) as client:
        result = await client.call_tool("get_shelf_trim", {})
    assert result.is_error is False
    assert result.structured_content == rest


async def test_mcp_unavailable_when_empty(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_shelf_trim", {})
    assert result.structured_content is not None
    assert result.structured_content["available"] is False
