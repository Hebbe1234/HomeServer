import json
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import httpx
import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import SecretStr
from sqlalchemy import Engine, text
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


# ---- tinker block and Done button ----

GUARD = "guard-secret"
HEADERS = {"X-Admin-Token": GUARD}
GH = "https://api.github.com"


def _admin_app(database_url: str) -> FastAPI:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        github_repo="o/r",
        admin_token=SecretStr(GUARD),
        github_admin_token=SecretStr("ghp_x"),
        github_token=SecretStr("t"),
        allowed_hosts="testserver",
    )
    return create_app(settings, clock=FixedClock(NOW))


@respx.mock
async def test_tinker_block_in_the_first_free_evening(database_url: str, session: Session) -> None:
    _mock(HUMAN, ALL_OPEN)
    app = _brief_app(database_url, session, NOW)  # Tuesday 2026-12-15 12:00 UTC
    block = (await get(app)).json()["tinker_block"]
    app.state.engine.dispose()
    assert block == {
        "start": "2026-12-15T19:00:00+01:00",
        "end": "2026-12-15T19:20:00+01:00",
        "numbers": [1],
    }


@respx.mock
async def test_no_items_means_no_tinker_block(database_url: str, session: Session) -> None:
    _mock([], [])
    app = _brief_app(database_url, session, NOW)
    body = (await get(app)).json()
    app.state.engine.dispose()
    assert body["tinker_block"] is None


def _done_client(database_url: str) -> TestClient:
    return TestClient(_admin_app(database_url))


@pytest.fixture
def clean_audit(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM admin_audit"))


def _issue_json(labels: list[str], state: str = "open") -> dict[str, object]:
    return {
        "number": 5,
        "title": "t",
        "state": state,
        "html_url": "https://github.com/o/r/issues/5",
        "labels": [{"name": x} for x in labels],
    }


def _board(options: list[str]) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        q = payload["query"]
        if "projectItems" in q:
            nodes = [{"id": "ITEM", "project": {"number": 7}}]
            data = {"repository": {"issue": {"id": "N", "projectItems": {"nodes": nodes}}}}
            return httpx.Response(200, json={"data": data})
        options.append(payload["variables"]["o"])
        return httpx.Response(200, json={"data": {"updateProjectV2ItemFieldValue": {}}})

    respx.post(f"{GH}/graphql").mock(side_effect=handle)


@respx.mock
def test_done_closes_comments_sets_board_and_audits(
    database_url: str, engine: Engine, clean_audit: None
) -> None:
    respx.get(f"{GH}/repos/o/r/issues/5").mock(
        return_value=httpx.Response(200, json=_issue_json(["needs-human"]))
    )
    patch = respx.patch(f"{GH}/repos/o/r/issues/5").mock(
        return_value=httpx.Response(200, json=_issue_json(["needs-human"], "closed"))
    )
    comment = respx.post(f"{GH}/repos/o/r/issues/5/comments").mock(
        return_value=httpx.Response(201, json={})
    )
    options: list[str] = []
    _board(options)
    response = _done_client(database_url).post("/unblock/5/done", headers=HEADERS)
    assert response.status_code == 200, response.text
    assert response.json()["board_synced"] is True
    assert json.loads(patch.calls.last.request.content) == {
        "state": "closed",
        "state_reason": "completed",
    }
    assert json.loads(comment.calls.last.request.content) == {
        "body": "Done by owner via the Unblock desk"
    }
    assert options == ["98236657"]  # Done
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT action, issue_number FROM admin_audit")).all()
    assert [tuple(r) for r in rows] == [("unblock-done", 5)]


@respx.mock
def test_done_refuses_other_issues(database_url: str, engine: Engine, clean_audit: None) -> None:
    client = _done_client(database_url)
    route = respx.get(f"{GH}/repos/o/r/issues/5")
    patch = respx.patch(f"{GH}/repos/o/r/issues/5")
    route.mock(return_value=httpx.Response(200, json=_issue_json(["feature"])))
    assert client.post("/unblock/5/done", headers=HEADERS).status_code == 409
    route.mock(return_value=httpx.Response(200, json=_issue_json(["needs-human"], "closed")))
    assert client.post("/unblock/5/done", headers=HEADERS).status_code == 409
    route.mock(return_value=httpx.Response(404, json={}))
    assert client.post("/unblock/5/done", headers=HEADERS).status_code == 404
    assert patch.call_count == 0
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM admin_audit")).scalar() == 0


def test_done_needs_the_admin_token(database_url: str) -> None:
    client = _done_client(database_url)
    assert client.post("/unblock/5/done").status_code == 401
    assert client.post("/unblock/5/done", headers={"X-Admin-Token": "nope"}).status_code == 401
