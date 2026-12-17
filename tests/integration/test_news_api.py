from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from sqlalchemy import Engine, inspect
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.news import item_id
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.conftest import REPO_ROOT
from tests.integration.test_mcp import connect

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)


def seed(
    repo: Repository, link: str, minutes_ago: int, title: str = "Headline", now: datetime = NOW
) -> None:
    at = now - timedelta(minutes=minutes_ago)
    repo.upsert_record(
        Record(
            "news",
            "breaking",
            link,
            {"title": title, "link": link, "source": "Avis", "published": at.isoformat()},
            at,
        )
    )


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def app(database_url: str, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    app = create_app(
        Settings(database_url=database_url, home_lat=55.68, home_lon=12.57), clock=clock
    )
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


async def call(app: FastAPI, method: str, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, url)


async def test_empty_when_nothing_is_breaking(app: FastAPI) -> None:
    resp = await call(app, "GET", "/news/breaking")
    assert resp.status_code == 200
    assert resp.json() == {"items": []}


async def test_lists_active_items_newest_first_and_skips_old(
    app: FastAPI, session: Session
) -> None:
    repo = Repository(session)
    seed(repo, "https://x/a", 30, "Older")
    seed(repo, "https://x/b", 7, "Newer")
    seed(repo, "https://x/old", 200, "Too old")
    items = (await call(app, "GET", "/news/breaking")).json()["items"]
    assert [i["title"] for i in items] == ["Newer", "Older"]
    assert items[0]["link"] == "https://x/b" and items[0]["source"] == "Avis"
    assert items[0]["minutes_ago"] == 7
    assert items[0]["published"].startswith("2026-12-17T11:53:00")
    assert items[0]["id"] == item_id("https://x/b")


async def test_dismiss_hides_for_everyone_and_is_idempotent(app: FastAPI, session: Session) -> None:
    seed(Repository(session), "https://x/a", 5)
    ident = item_id("https://x/a")
    first = await call(app, "POST", f"/news/breaking/{ident}/dismiss")
    assert first.status_code == 200
    again = await call(app, "POST", f"/news/breaking/{ident}/dismiss")
    assert again.status_code == 200
    assert (await call(app, "GET", "/news/breaking")).json() == {"items": []}


async def test_unknown_id_is_404(app: FastAPI, session: Session) -> None:
    seed(Repository(session), "https://x/a", 5)
    resp = await call(app, "POST", "/news/breaking/0123456789abcdef/dismiss")
    assert resp.status_code == 404


async def test_dismissal_does_not_reappear_for_24_hours_and_is_pruned_after(
    app: FastAPI, session: Session, clock: FixedClock
) -> None:
    repo = Repository(session)
    seed(repo, "https://x/a", 5)
    await call(app, "POST", f"/news/breaking/{item_id('https://x/a')}/dismiss")
    clock.advance(timedelta(hours=2))
    assert (await call(app, "GET", "/news/breaking")).json() == {"items": []}
    # the same item, re-seen as new within the 24 h window, stays hidden
    seed(repo, "https://x/a", 1, now=clock.now())
    assert (await call(app, "GET", "/news/breaking")).json() == {"items": []}
    # a later dismissal prunes rows older than 24 h
    clock.advance(timedelta(hours=23))
    seed(repo, "https://x/b", 1, now=clock.now())
    resp = await call(app, "POST", f"/news/breaking/{item_id('https://x/b')}/dismiss")
    assert resp.status_code == 200
    assert repo.news_dismissed_ids(clock.now() - timedelta(hours=24)) == {item_id("https://x/b")}


async def test_mcp_tool_lists_breaking_and_is_read_only(app: FastAPI, session: Session) -> None:
    seed(Repository(session), "https://x/a", 5, "Headline")
    async with connect(app) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert tools["get_breaking_news"].annotations is not None
        assert tools["get_breaking_news"].annotations.read_only_hint is True
        result = await client.call_tool("get_breaking_news", {})
    assert result.is_error is False
    assert result.structured_content is not None
    assert [i["title"] for i in result.structured_content["items"]] == ["Headline"]


def test_migration_creates_and_drops_news_dismissal(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    cols = {c["name"] for c in inspect(engine).get_columns("news_dismissal")}
    assert {"item_id", "dismissed_at"} <= cols
    try:
        command.downgrade(config, "0061")
        assert "news_dismissal" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "news_dismissal" in inspect(engine).get_table_names()
