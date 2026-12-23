from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.dev_activity import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.store.models import TasteDecisionRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
GUARD = "guard-token-guard-token"
HEADERS = {"X-Admin-Token": GUARD}


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    settings = Settings(
        database_url=database_url,  # type: ignore[arg-type]
        home_lat=55.68,
        home_lon=12.57,
        admin_token=GUARD,  # type: ignore[arg-type]
    )
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


def seed(session: Session) -> None:
    rows = [
        (1, "Fuel budget card", "approved", ["money"], "nice one"),
        (2, "Money digest", "rejected", ["money", "brief"], "not for me"),
        (3, "Cheap spend view", "approved", ["money"], None),
        (4, "Rain forecast", "waiting", ["weather"], None),
    ]
    for n, title, outcome, themes, quote in rows:
        session.add(
            TasteDecisionRow(
                issue_number=n,
                title=title,
                outcome=outcome,
                themes=themes,
                created_at=NOW - timedelta(days=10 - n),
                decided_at=None if outcome == "waiting" else NOW - timedelta(days=5 - n),
                days_waited=5,
                owner_quote=quote,
                refreshed_at=NOW,
            )
        )
    session.commit()


async def call(app: FastAPI, method: str, path: str, **kw: object) -> httpx.Response:
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 1))
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as c:
        return await c.request(method, path, **kw)  # type: ignore[arg-type]


async def test_taste_empty_is_valid(app: FastAPI) -> None:
    r = await call(app, "GET", "/taste")
    assert r.status_code == 200
    assert r.json() == {"themes": [], "recent": [], "refreshed_at": None}
    md = await call(app, "GET", "/taste.md")
    assert md.status_code == 200 and "no data yet" in md.text


async def test_taste_stats_and_recent(app: FastAPI, session: Session) -> None:
    seed(session)
    data = (await call(app, "GET", "/taste")).json()
    money = next(t for t in data["themes"] if t["theme"] == "money")
    assert (money["approved"], money["rejected"], money["sample_size"]) == (2, 1, 3)
    assert money["approval_rate"] == pytest.approx(2 / 3)
    assert money["too_few"] is False
    assert data["refreshed_at"] is not None
    assert {d["issue_number"] for d in data["recent"]} == {1, 2, 3, 4}
    first = next(d for d in data["recent"] if d["issue_number"] == 1)
    assert first["owner_quote"] == "nice one" and first["outcome"] == "approved"


async def test_markdown_has_quotes(app: FastAPI, session: Session) -> None:
    seed(session)
    md = await call(app, "GET", "/taste.md")
    assert md.headers["content-type"].startswith("text/markdown")
    assert "## money" in md.text and '"not for me"' in md.text
    assert "#4" not in md.text  # waiting is not a notable decision


async def test_strike_and_unstrike(app: FastAPI, session: Session) -> None:
    seed(session)
    r = await call(app, "POST", "/admin/taste/2/strike", headers=HEADERS)
    assert r.status_code == 204
    data = (await call(app, "GET", "/taste")).json()
    money = next(t for t in data["themes"] if t["theme"] == "money")
    assert money["rejected"] == 0 and money["approval_rate"] == 1.0
    assert all(t["theme"] != "brief" for t in data["themes"])
    assert 2 not in {d["issue_number"] for d in data["recent"]}
    assert "not for me" not in (await call(app, "GET", "/taste.md")).text
    audit = Repository(session).list_audit()
    assert [(a.action, a.issue_number) for a in audit] == [("taste-strike", 2)]

    r = await call(app, "POST", "/admin/taste/2/unstrike", headers=HEADERS)
    assert r.status_code == 204
    data = (await call(app, "GET", "/taste")).json()
    assert 2 in {d["issue_number"] for d in data["recent"]}
    assert "not for me" in (await call(app, "GET", "/taste.md")).text
    assert Repository(session).list_audit()[0].action == "taste-unstrike"


async def test_include_struck_lists_struck_rows_but_keeps_stats_clean(
    app: FastAPI, session: Session
) -> None:
    seed(session)
    await call(app, "POST", "/admin/taste/2/strike", headers=HEADERS)
    data = (await call(app, "GET", "/taste", params={"include_struck": "true"})).json()
    money = next(t for t in data["themes"] if t["theme"] == "money")
    assert money["rejected"] == 0 and money["approval_rate"] == 1.0
    by_issue = {d["issue_number"]: d for d in data["recent"]}
    assert by_issue[2]["struck"] is True and by_issue[1]["struck"] is False
    plain = (await call(app, "GET", "/taste")).json()
    assert 2 not in {d["issue_number"] for d in plain["recent"]}


async def test_strike_is_idempotent_without_extra_audit(app: FastAPI, session: Session) -> None:
    seed(session)
    for _ in range(2):
        assert (
            await call(app, "POST", "/admin/taste/1/strike", headers=HEADERS)
        ).status_code == 204
    assert len(Repository(session).list_audit()) == 1


async def test_strike_auth_and_unknown(app: FastAPI, session: Session) -> None:
    seed(session)
    assert (await call(app, "POST", "/admin/taste/1/strike")).status_code == 401
    bad = {"X-Admin-Token": "nope"}
    assert (await call(app, "POST", "/admin/taste/1/strike", headers=bad)).status_code == 401
    assert (await call(app, "POST", "/admin/taste/99/strike", headers=HEADERS)).status_code == 404
    assert Repository(session).list_audit() == []


async def test_strike_404_without_admin_token(database_url: str, session: Session) -> None:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)  # type: ignore[arg-type]
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    try:
        r = await call(app, "POST", "/admin/taste/1/strike", headers=HEADERS)
        assert r.status_code == 404
    finally:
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


async def test_mcp_matches_rest(app: FastAPI, session: Session) -> None:
    seed(session)
    rest = (await call(app, "GET", "/taste")).json()
    async with connect(app) as client:
        result = await client.call_tool("get_taste", {})
        tools = {t.name: t for t in (await client.list_tools()).tools}
    assert result.is_error is False
    assert result.structured_content == rest
    assert tools["get_taste"].annotations is not None
    assert tools["get_taste"].annotations.read_only_hint is True


async def test_used_column_from_autopsy_verdicts(app: FastAPI, session: Session) -> None:
    from homeserver.sources.base import Record

    seed(session)
    Repository(session).upsert_record(
        Record(
            "autopsy",
            "verdict",
            "1",
            {"epic": 1, "title": "Fuel", "closed": "2026-11-01", "label": "unused", "keys": []},
            NOW,
        )
    )
    session.commit()
    data = (await call(app, "GET", "/taste")).json()
    used = {d["issue_number"]: d["used"] for d in data["recent"]}
    assert used == {1: "unused", 2: "-", 3: "-", 4: "-"}
    md = (await call(app, "GET", "/taste.md")).text
    assert "#1 approved after 5d: Fuel budget card [used: unused]" in md
    assert "#3 approved after 5d: Cheap spend view [used: -]" in md
