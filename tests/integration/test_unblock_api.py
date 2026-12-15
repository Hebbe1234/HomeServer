from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import httpx
import pytest
import respx
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import SecretStr
from sqlalchemy.orm import Session

from homeserver.api.dev_activity import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
ISSUES = "https://api.github.com/repos/o/r/issues"


def _issue(n: int, title: str, body: str, labels: list[str], created: str) -> dict[str, object]:
    return {
        "number": n,
        "title": title,
        "body": body,
        "state": "open",
        "html_url": f"https://github.com/o/r/issues/{n}",
        "created_at": created,
        "labels": [{"name": x} for x in labels],
    }


HUMAN = [
    _issue(1, "Human: make token", "- [ ] a\n- [ ] b", ["needs-human"], "2026-12-05T00:00:00Z"),
    _issue(2, "Human: parked", "x", ["needs-human", "parked"], "2026-12-01T00:00:00Z"),
]
ALL_OPEN = [
    *HUMAN,
    _issue(3, "Switch on feed", "Depends on #1", [], "2026-12-06T00:00:00Z"),
]


def _mock(human: list[dict[str, object]], all_open: list[dict[str, object]]) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        wanted = human if request.url.params.get("labels") == "needs-human" else all_open
        return httpx.Response(200, json=wanted)

    respx.get(ISSUES).mock(side_effect=answer)


def _app(token: str | None, database_url: str) -> FastAPI:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        github_token=SecretStr(token) if token else None,
        github_repo="o/r",
    )
    return create_app(settings, clock=FixedClock(NOW))


@pytest.fixture
def app(database_url: str) -> Iterator[FastAPI]:
    app = _app("tok", database_url)
    yield app
    app.state.engine.dispose()


async def get(app: FastAPI, path: str = "/unblock") -> httpx.Response:
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 1))
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as c:
        return await c.get(path)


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


@respx.mock
async def test_ranked_items_and_total_line(app: FastAPI) -> None:
    _mock(HUMAN, ALL_OPEN)
    body = (await get(app)).json()
    assert body["error"] is None
    assert body["items"] == [
        {
            "number": 1,
            "title": "Human: make token",
            "age_days": 10,
            "minutes": 10,
            "kind": "task",
            "unlocks": ["Switch on feed"],
        }
    ]
    assert body["total"] == "1 thing, about 10 minutes, would switch on Switch on feed"


@respx.mock
async def test_empty_list(app: FastAPI) -> None:
    _mock([], [])
    body = (await get(app)).json()
    assert body["items"] == [] and body["error"] is None
    assert body["total"] == "Nothing is waiting on you."


@respx.mock
async def test_github_error_gives_empty_list_with_error_not_500(app: FastAPI) -> None:
    respx.get(ISSUES).mock(return_value=httpx.Response(500, text="secret body"))
    response = await get(app)
    assert response.status_code == 200
    body = response.json()
    assert body["items"] == [] and body["error"] == "github request failed: HTTP 500"
    assert "secret" not in response.text


async def test_without_token_is_empty_with_error(database_url: str) -> None:
    app = _app(None, database_url)
    body = (await get(app)).json()
    app.state.engine.dispose()
    assert body["items"] == [] and body["error"]


@respx.mock
async def test_limit_setting(database_url: str) -> None:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        github_token=SecretStr("t"),
        github_repo="o/r",
        unblock_limit=1,
    )
    app = create_app(settings, clock=FixedClock(NOW))
    many = [_issue(n, f"H{n}", "- [ ] a", ["needs-human"], "2026-12-01T00:00:00Z") for n in (1, 2)]
    _mock(many, many)
    body = (await get(app)).json()
    app.state.engine.dispose()
    assert len(body["items"]) == 1


@respx.mock
async def test_mcp_matches_rest(app: FastAPI) -> None:
    _mock(HUMAN, ALL_OPEN)
    rest = (await get(app)).json()
    async with connect(app) as client:
        result = await client.call_tool("get_unblock", {})
        tools = {t.name: t for t in (await client.list_tools()).tools}
    assert result.is_error is False
    assert result.structured_content == rest
    assert tools["get_unblock"].annotations is not None
    assert tools["get_unblock"].annotations.read_only_hint is True


SUNDAY = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)
MONDAY = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


def _brief_app(database_url: str, session: Session, now: datetime) -> FastAPI:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        github_token=SecretStr("t"),
        github_repo="o/r",
    )
    app = create_app(settings, clock=FixedClock(now))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


@respx.mock
async def test_sunday_brief_has_the_unblock_line(database_url: str, session: Session) -> None:
    _mock(HUMAN, ALL_OPEN)
    app = _brief_app(database_url, session, SUNDAY)
    text = (await get(app, "/brief")).json()["text"]
    app.state.engine.dispose()
    assert "Waiting on you: 1 thing, about 10 minutes, would switch on Switch on feed." in text


@respx.mock
async def test_weekday_brief_has_no_line_and_makes_no_github_call(
    database_url: str, session: Session
) -> None:
    route = respx.get(ISSUES).mock(return_value=httpx.Response(200, json=[]))
    app = _brief_app(database_url, session, MONDAY)
    text = (await get(app, "/brief")).json()["text"]
    app.state.engine.dispose()
    assert "Waiting on you" not in text
    assert route.call_count == 0


@respx.mock
async def test_empty_sunday_brief_has_no_line(database_url: str, session: Session) -> None:
    _mock([], [])
    app = _brief_app(database_url, session, SUNDAY)
    text = (await get(app, "/brief")).json()["text"]
    app.state.engine.dispose()
    assert "Waiting on you" not in text
