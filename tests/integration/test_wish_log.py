from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from homeserver.store.models import WishEventRow
from homeserver.wish_log import WishLog
from tests.helpers import FixedClock
from tests.integration.test_mcp import app, clock, connect, settings, source  # noqa: F401


@pytest.fixture
def inline(app: FastAPI) -> None:  # noqa: F811
    """The test session is shared between threads, so record inline instead of in the background."""
    log: WishLog = app.state.wish_log
    log.record_in_background = log.record  # type: ignore[method-assign]


pytestmark = pytest.mark.usefixtures("inline")


def rows(session: Session) -> list[WishEventRow]:
    session.expire_all()
    return list(session.scalars(select(WishEventRow).order_by(WishEventRow.id)))


async def test_ok_and_empty_tool_calls(app: FastAPI, session: Session) -> None:  # noqa: F811
    async with connect(app) as client:
        await client.call_tool("source_status", {})
        await client.call_tool("get_weather", {})  # no weather data yet
        await client.call_tool("get_task_history", {"days": 7})
    await app.state.wish_log.drain()
    got = rows(session)
    assert [(r.kind, r.name) for r in got] == [
        ("tool", "source_status"),
        ("tool", "get_weather"),
        ("tool", "get_task_history"),
    ]
    assert got[1].outcome == "empty"
    assert all(r.duration_ms >= 0 and r.term is None for r in got)


async def test_error_tool_call(app: FastAPI, session: Session) -> None:  # noqa: F811
    async with connect(app) as client:
        result = await client.call_tool("get_event_dossier", {"event_id": "nope"})
        bad = await client.call_tool("no_such_tool", {})
    await app.state.wish_log.drain()
    assert result is not None
    assert bad.is_error
    got = rows(session)
    assert got[-1].outcome == "error"
    assert got[-1].name == "no_such_tool"


async def test_arguments_never_stored(app: FastAPI, session: Session) -> None:  # noqa: F811
    async with connect(app) as client:
        await client.call_tool("get_task_history", {"days": 12345})
        await client.call_tool("get_event_dossier", {"event_id": "SECRET-ID"})
    await app.state.wish_log.drain()
    for r in rows(session):
        assert "SECRET-ID" not in repr(vars(r)) and "12345" not in repr(vars(r))
        assert r.term is None


async def test_mcp_search_zero_hits_stores_normalised_term(
    app: FastAPI,  # noqa: F811
    session: Session,
) -> None:
    async with connect(app) as client:
        await client.call_tool("search", {"query": "  Zzzqqx   NOTHING "})
    await app.state.wish_log.drain()
    (row,) = rows(session)
    assert (row.kind, row.name, row.outcome, row.term) == (
        "search",
        "search",
        "empty",
        "zzzqqx nothing",
    )


def test_rest_search_zero_hits(app: FastAPI, session: Session) -> None:  # noqa: F811
    http = TestClient(app, base_url="http://localhost")
    assert http.get("/search", params={"q": "Zzzqqx  Nothing"}).status_code == 200
    (row,) = rows(session)
    assert (row.kind, row.outcome, row.term) == ("search", "empty", "zzzqqx nothing")


async def test_recording_failure_is_swallowed(app: FastAPI, session: Session) -> None:  # noqa: F811
    def boom() -> None:
        raise RuntimeError("db down")

    app.state.wish_log._open_repo = boom
    async with connect(app) as client:
        result = await client.call_tool("source_status", {})
    await app.state.wish_log.drain()
    assert not result.is_error
    http = TestClient(app, base_url="http://localhost")
    assert http.get("/search", params={"q": "zzzqqx"}).status_code == 200
    assert rows(session) == []


def test_purge_removes_old_rows(app: FastAPI, session: Session, clock: FixedClock) -> None:  # noqa: F811
    log: WishLog = app.state.wish_log
    now = clock.now()
    for age in (100, 91, 89, 1):
        session.add(
            WishEventRow(
                ts=now - timedelta(days=age),
                kind="tool",
                name=f"t{age}",
                outcome="ok",
                duration_ms=1,
            )
        )
    session.flush()
    assert log.purge() == 2
    assert sorted(r.name for r in rows(session)) == ["t1", "t89"]


def test_default_retention(settings) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    assert settings.wish_log_retention_days == 90


async def test_background_recording_path(app: FastAPI, session: Session) -> None:  # noqa: F811
    log: WishLog = app.state.wish_log
    del log.record_in_background  # drop the inline override: use the real background path
    async with connect(app) as client:
        await client.call_tool("source_status", {})
    await log.drain()
    assert [r.name for r in rows(session)] == ["source_status"]
