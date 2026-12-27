from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.moot_state import run_moot
from homeserver.sources.base import Record
from homeserver.store.models import MootSuggestionRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.test_mcp import connect

NOW = datetime(2026, 12, 27, 8, 0, tzinfo=UTC)
CLOSE = "https://api.todoist.com/api/v1/tasks/{}/close"


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(
        database_url=database_url, home_lat=55.68, home_lon=12.57, todoist_token=SecretStr("tok")
    )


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


def _tasks(session: Session, *titles: str) -> None:
    tasks = [
        {"id": str(i), "content": t, "due": None, "priority": 1, "project_id": "p"}
        for i, t in enumerate(titles, 1)
    ]
    Repository(session).upsert_record(
        Record("todoist", "task_snapshot", NOW.isoformat(), {"tasks": tasks}, NOW)
    )
    session.flush()


def _row(session: Session, task_id: str = "1", status: str = "open") -> int:
    session.query(MootSuggestionRow).delete()
    r = MootSuggestionRow(
        task_id=task_id,
        title="Buy milk 3 Dec",
        signal="date_passed",
        why="date 3 Dec in the title has passed",
        status=status,
        created_at=NOW - timedelta(hours=3),
    )
    session.add(r)
    session.commit()
    return int(r.id)


async def call(app: FastAPI, method: str, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, url)


async def test_get_without_a_suggestion_is_null(app: FastAPI, session: Session) -> None:
    session.query(MootSuggestionRow).delete()
    session.commit()
    assert (await call(app, "GET", "/moot")).json() == {"moot": None}


async def test_get_returns_the_open_suggestion(app: FastAPI, session: Session) -> None:
    mid = _row(session)
    body = (await call(app, "GET", "/moot")).json()["moot"]
    assert body["id"] == mid
    assert body["task_id"] == "1"
    assert body["signal"] == "date_passed"
    assert "3 Dec" in body["why"]


async def test_close_completes_the_task_in_todoist_and_marks_the_row(
    app: FastAPI, session: Session
) -> None:
    _tasks(session, "Buy milk 3 Dec", "Call mum")
    mid = _row(session)
    with respx.mock:
        route = respx.post(CLOSE.format("1")).respond(204)
        res = await call(app, "POST", f"/moot/{mid}/close")
    assert res.status_code == 200
    assert res.json()["status"] == "closed"
    assert route.call_count == 1
    row = session.get(MootSuggestionRow, mid)
    assert row is not None
    session.refresh(row)
    assert row.status == "closed"
    assert row.answered_at is not None
    assert (await call(app, "GET", "/moot")).json() == {"moot": None}
    with respx.mock(assert_all_called=False):
        again = await call(app, "POST", f"/moot/{mid}/close")
    assert again.status_code == 409


async def test_close_leaves_the_row_open_when_todoist_fails(app: FastAPI, session: Session) -> None:
    _tasks(session, "Buy milk 3 Dec")
    mid = _row(session)
    with respx.mock:
        respx.post(CLOSE.format("1")).respond(500)
        res = await call(app, "POST", f"/moot/{mid}/close")
    assert res.status_code == 502
    row = session.get(MootSuggestionRow, mid)
    assert row is not None
    session.refresh(row)
    assert row.status == "open"


async def test_keep_marks_the_row_without_touching_todoist(app: FastAPI, session: Session) -> None:
    _tasks(session, "Buy milk 3 Dec")
    mid = _row(session)
    with respx.mock(assert_all_called=False) as mock:
        route = mock.post(url__regex=r"https://api\.todoist\.com/.*").respond(204)
        res = await call(app, "POST", f"/moot/{mid}/keep")
    assert res.status_code == 200
    assert res.json()["status"] == "kept"
    assert route.call_count == 0
    assert (await call(app, "POST", f"/moot/{mid}/close")).status_code == 409


async def test_unknown_id_is_404(app: FastAPI) -> None:
    assert (await call(app, "POST", "/moot/99999/close")).status_code == 404
    assert (await call(app, "POST", "/moot/99999/keep")).status_code == 404


def test_job_stores_one_suggestion_and_never_closes(
    session: Session, settings: Settings, clock: FixedClock
) -> None:
    session.query(MootSuggestionRow).delete()
    _tasks(session, "Call mum", "Buy milk 3 Dec", "Pay rent 1 Dec")
    repo = Repository(session)
    with respx.mock(assert_all_called=False) as mock:
        route = mock.post(url__regex=r"https://api\.todoist\.com/.*").respond(204)
        assert run_moot(repo, settings, clock) is True
        assert run_moot(repo, settings, clock) is False  # one open at a time
    assert route.call_count == 0
    rows = session.scalars(select(MootSuggestionRow)).all()
    assert [(r.task_id, r.status) for r in rows] == [("2", "open")]


def test_kept_task_is_never_suggested_again(
    session: Session, settings: Settings, clock: FixedClock
) -> None:
    session.query(MootSuggestionRow).delete()
    _tasks(session, "Buy milk 3 Dec", "Pay rent 1 Dec")
    repo = Repository(session)
    assert run_moot(repo, settings, clock) is True
    first = session.scalars(select(MootSuggestionRow)).one()
    first.status = "kept"
    session.flush()
    assert run_moot(repo, settings, clock) is True
    assert {(r.task_id, r.status) for r in session.scalars(select(MootSuggestionRow))} == {
        (first.task_id, "kept"),
        ("2" if first.task_id == "1" else "1", "open"),
    }
    session.scalars(
        select(MootSuggestionRow).where(MootSuggestionRow.status == "open")
    ).one().status = "kept"
    session.flush()
    assert run_moot(repo, settings, clock) is False


def test_job_retires_an_open_suggestion_whose_task_is_gone(
    session: Session, settings: Settings, clock: FixedClock
) -> None:
    _row(session, task_id="99")
    _tasks(session, "Call mum")
    assert run_moot(Repository(session), settings, clock) is False
    row = session.scalars(select(MootSuggestionRow)).one()
    assert row.status == "closed"


def test_job_without_tasks_does_nothing(
    session: Session, settings: Settings, clock: FixedClock
) -> None:
    session.query(MootSuggestionRow).delete()
    assert run_moot(Repository(session), settings, clock) is False


async def test_mcp_get_moot(app: FastAPI, session: Session) -> None:
    mid = _row(session)
    async with connect(app) as client:
        res = await client.call_tool("get_moot", {})
    assert res.structured_content is not None
    assert res.structured_content["moot"]["id"] == mid
