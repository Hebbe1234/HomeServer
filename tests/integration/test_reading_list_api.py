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

from homeserver.api.reading_list import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import get_reading_list
from homeserver.source_pages import default_badges
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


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


def bookmark(
    session: Session,
    id: int,
    title: str,
    folder: str = "unread",
    days_ago: int = 1,
    archived: bool = False,
    gone: bool = False,
    url: str | None = None,
) -> None:
    saved = NOW - timedelta(days=days_ago)
    titles = {"unread": "Home", "archive": "Archive", "longreads": "Long reads"}
    Repository(session).upsert_record(
        Record(
            "instapaper",
            "bookmark",
            str(id),
            {
                "id": id,
                "url": url or f"https://www.example.com/{id}",
                "title": title,
                "progress": 0.25,
                "liked": id == 1,
                "archived": archived,
                "saved_at": saved.isoformat(),
                "tags": ["x"],
                "folder": folder,
                "folder_title": titles[folder],
                "gone": gone,
            },
            NOW,
        )
    )


def seed(session: Session) -> None:
    bookmark(session, 1, "Alpha", days_ago=1)
    bookmark(session, 2, "Bravo", days_ago=10)
    bookmark(session, 3, "Charlie", folder="longreads", days_ago=5)
    bookmark(session, 4, "Delta", folder="archive", days_ago=30, archived=True)
    bookmark(session, 5, "Echo", days_ago=2, gone=True)
    Repository(session).mark_success("instapaper", NOW - timedelta(hours=1))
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


def test_query_hides_gone_and_counts(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)

    result = get_reading_list(Repository(session), settings, clock)

    assert [i.title for i in result.items] == ["Alpha", "Charlie", "Bravo", "Delta"]
    assert [(f.slug, f.count, f.unread) for f in result.folders] == [
        ("unread", 2, 2),
        ("longreads", 1, 1),
        ("archive", 1, 0),
    ]
    assert result.unread_total == 3
    assert result.oldest_unread == NOW - timedelta(days=10)
    assert result.items[0].domain == "example.com"
    assert result.as_of == NOW - timedelta(hours=1)
    assert result.stale is False


def test_query_stale(settings: Settings, session: Session) -> None:
    seed(session)

    result = get_reading_list(Repository(session), settings, FixedClock(NOW + timedelta(days=2)))

    assert result.stale is True


def test_query_filters(settings: Settings, session: Session, clock: FixedClock) -> None:
    seed(session)
    repo = Repository(session)

    assert [i.title for i in get_reading_list(repo, settings, clock, folder="unread").items] == [
        "Alpha",
        "Bravo",
    ]
    assert [i.title for i in get_reading_list(repo, settings, clock, unread_only=True).items] == [
        "Alpha",
        "Charlie",
        "Bravo",
    ]
    assert get_reading_list(repo, settings, clock, folder="nope").items == []
    assert get_reading_list(repo, settings, clock, folder="archive", unread_only=True).items == []


async def test_rest_empty(app: FastAPI) -> None:
    response = await get(app, "/reading-list")

    assert response.status_code == 200
    assert response.json() == {
        "folders": [],
        "items": [],
        "unread_total": 0,
        "oldest_unread": None,
        "as_of": None,
        "stale": False,
    }


async def test_rest_returns_data_and_filters(app: FastAPI, session: Session) -> None:
    seed(session)

    body = (await get(app, "/reading-list")).json()
    assert body["items"][0] == {
        "id": "1",
        "title": "Alpha",
        "url": "https://www.example.com/1",
        "domain": "example.com",
        "saved_at": "2026-11-24T12:00:00Z",
        "progress": 0.25,
        "liked": True,
        "archived": False,
        "tags": ["x"],
        "folder": "unread",
    }
    assert "Echo" not in [i["title"] for i in body["items"]]
    by_folder = (await get(app, "/reading-list?folder=longreads")).json()
    assert [i["title"] for i in by_folder["items"]] == ["Charlie"]
    unread = (await get(app, "/reading-list?unread=true")).json()
    assert "Delta" not in [i["title"] for i in unread["items"]]
    unknown = (await get(app, "/reading-list?folder=nope")).json()
    assert unknown["items"] == []
    assert len(unknown["folders"]) == 3


async def test_mcp_matches_rest(app: FastAPI, session: Session) -> None:
    seed(session)
    rest: dict[str, Any] = (await get(app, "/reading-list?folder=unread&unread=true")).json()

    async with connect(app) as client:
        result = await client.call_tool(
            "get_reading_list", {"folder": "unread", "unread_only": True}
        )

    assert result.is_error is False
    assert result.structured_content == rest


async def test_mcp_empty(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_reading_list", {})

    assert result.is_error is False
    assert result.structured_content is not None
    assert result.structured_content["items"] == []


def test_badge_counts_unread_and_none_when_zero(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    badge = next(b for b in default_badges.all() if b.id == "instapaper")
    assert badge.label == "Instapaper"
    assert badge.count_fn is not None
    repo = Repository(session)
    assert not badge.count_fn(repo, settings, clock)

    seed(session)

    assert badge.count_fn(repo, settings, clock) == 3
