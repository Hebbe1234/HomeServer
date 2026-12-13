"""Tap events on the timeline, via MCP and the tag admin API (#1465)."""

from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.store.repo import Repository
from homeserver.tap import TapRepo
from homeserver.timeline import get_timeline
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
GUARD = "guard-secret"
HEADERS = {"X-Admin-Token": GUARD}


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        admin_token=GUARD,  # type: ignore[arg-type]
        allowed_hosts="testserver,localhost",
    )


@pytest.fixture
def app(settings: Settings, session: Session) -> Iterator[FastAPI]:
    app = create_app(settings, clock=FixedClock(NOW + timedelta(hours=1)))

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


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


def seed(session: Session) -> None:
    taps = TapRepo(session)
    tag, _ = taps.create_tag("Bin out", "log", None)
    gone, _ = taps.create_tag("Left", "log", None)
    taps.tap(tag, NOW)
    ev, _ = taps.tap(gone, NOW + timedelta(minutes=5))
    taps.undo(gone, ev.id, NOW + timedelta(minutes=6))
    timer, _ = taps.create_tag("Laundry", "timer", None, timer_minutes=55)
    taps.tap(timer, NOW + timedelta(minutes=10))


def test_timeline_adapter_lists_events_and_skips_undone(
    settings: Settings, session: Session
) -> None:
    seed(session)
    result = get_timeline(
        Repository(session),
        settings,
        FixedClock(NOW + timedelta(hours=1)),
        date(2026, 12, 13),
        date(2026, 12, 13),
        sources=["tap"],
    )
    assert [(e.source, e.title) for e in result] == [
        ("tap", "Bin out"),
        ("tap", "Laundry"),
    ]
    assert result[1].summary == "timer, 55 min"


async def test_get_tap_events_tool(app: FastAPI, session: Session) -> None:
    seed(session)
    async with connect(app) as client:
        tools = {t.name for t in (await client.list_tools()).tools}
        everything = await client.call_tool("get_tap_events", {})
        later = await client.call_tool("get_tap_events", {"since": "2026-12-13T12:09:00+00:00"})
        bad = await client.call_tool("get_tap_events", {"since": "yesterday"})
    assert "get_tap_events" in tools
    body = everything.structured_content
    assert body is not None
    assert [e["label"] for e in body["events"]] == ["Laundry", "Bin out"]
    assert body["events"][0]["due_at"] == "2026-12-13T13:05:00Z"
    assert later.structured_content is not None
    assert [e["label"] for e in later.structured_content["events"]] == ["Laundry"]
    assert bad.is_error is True


def test_tag_admin_requires_token(app: FastAPI) -> None:
    client = TestClient(app)
    assert client.get("/admin/tap/tags").status_code == 401
    assert client.get("/admin/tap/tags", headers={"X-Admin-Token": "no"}).status_code == 401


def test_tag_admin_404_when_admin_disabled(settings: Settings, database_url: str) -> None:
    app = create_app(settings.model_copy(update={"admin_token": None}))
    assert TestClient(app).get("/admin/tap/tags", headers=HEADERS).status_code == 404
    app.state.engine.dispose()


def test_tag_admin_flow(app: FastAPI, session: Session) -> None:
    client = TestClient(app)
    created = client.post(
        "/admin/tap/tags",
        headers=HEADERS,
        json={"label": "Laundry", "action": "timer", "timer_minutes": 55},
    )
    assert created.status_code == 201
    made = created.json()
    assert made["tag"]["timer_minutes"] == 55
    assert made["path"] == f"/tap/{made['tag']['id']}?t={made['token']}"
    tag_id = made["tag"]["id"]

    listed = client.get("/admin/tap/tags", headers=HEADERS).json()["tags"]
    assert [t["id"] for t in listed] == [tag_id]
    assert "token" not in listed[0] and "token_hash" not in listed[0]

    off = client.post(f"/admin/tap/tags/{tag_id}/enabled", headers=HEADERS, json={"enabled": False})
    assert off.status_code == 200 and off.json()["enabled"] is False
    taps = TapRepo(session)
    assert taps.authorize(tag_id, made["token"]) is None

    client.post(f"/admin/tap/tags/{tag_id}/enabled", headers=HEADERS, json={"enabled": True})
    rotated = client.post(f"/admin/tap/tags/{tag_id}/rotate", headers=HEADERS)
    assert rotated.status_code == 200
    new = rotated.json()["token"]
    assert new != made["token"]
    assert taps.authorize(tag_id, made["token"]) is None
    assert taps.authorize(tag_id, new) is not None


def test_tag_admin_errors(app: FastAPI) -> None:
    client = TestClient(app)
    bad = client.post("/admin/tap/tags", headers=HEADERS, json={"label": "x", "action": "timer"})
    assert bad.status_code == 422
    assert (
        client.post(
            "/admin/tap/tags/999/enabled", headers=HEADERS, json={"enabled": True}
        ).status_code
        == 404
    )
    assert client.post("/admin/tap/tags/999/rotate", headers=HEADERS).status_code == 404
