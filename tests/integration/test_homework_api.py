import json
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import respx
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import Engine, inspect
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.models import HomeworkAnswerRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.conftest import REPO_ROOT

NOW = datetime(2026, 12, 28, 9, 0, tzinfo=UTC)
COMMENTS = "https://api.todoist.com/api/v1/comments"


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    settings = Settings(  # type: ignore[call-arg]
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        todoist_token=SecretStr("tok"),
        homework_skip_words="emma",
    )
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


def _store(session: Session, tasks: list[dict[str, Any]]) -> None:
    full = [{"due": None, "priority": 1, "project_id": "p", "labels": [], **t} for t in tasks]
    Repository(session).upsert_record(
        Record("todoist", "task_snapshot", NOW.isoformat(), {"tasks": full}, NOW)
    )
    session.flush()


def _tasks() -> list[dict[str, Any]]:
    return [
        {"id": "10", "content": "Find tandlæge med aftentider", "labels": ["lektie"]},
        {"id": "20", "content": "Sammenlign cykellåse", "labels": ["lektie", "x"]},
        {"id": "30", "content": "Ikke lektie", "labels": ["gemt"]},
        {"id": "40", "content": "Gave til Emma", "labels": ["lektie"]},
        {"id": "50", "content": "Med noter", "labels": ["lektie"], "has_description": True},
    ]


async def _call(app: FastAPI, method: str, url: str, **kw: Any) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, url, **kw)


async def test_queue_lists_only_safe_unanswered_lektie_tasks(
    app: FastAPI, session: Session
) -> None:
    _store(session, _tasks())
    response = await _call(app, "GET", "/homework")
    body = response.json()
    assert [t["id"] for t in body["queue"]] == ["20", "10"]
    assert {s["id"]: s["skip_reason"] for s in body["skipped"]} == {
        "40": "skip word",
        "50": "description",
    }


async def test_queue_is_empty_without_snapshot(app: FastAPI) -> None:
    response = await _call(app, "GET", "/homework")
    assert response.json() == {"queue": [], "skipped": []}


async def test_answer_writes_prefixed_comment_and_records_row(
    app: FastAPI, session: Session
) -> None:
    _store(session, _tasks())
    with respx.mock:
        route = respx.post(COMMENTS).respond(json={"id": "c9"})
        response = await _call(app, "POST", "/homework/10/answer", json={"text": " Tre valg. "})
    assert response.status_code == 200
    assert response.json()["comment_id"] == "c9"
    assert json.loads(route.calls.last.request.content) == {
        "task_id": "10",
        "content": "Lektie: Tre valg.",
    }
    assert session.get(HomeworkAnswerRow, "10") is not None
    after = await _call(app, "GET", "/homework")
    assert [t["id"] for t in after.json()["queue"]] == ["20"]


@pytest.mark.parametrize("task_id", ["30", "999", "40", "50"])
async def test_answer_refused_for_tasks_outside_the_queue(
    app: FastAPI, session: Session, task_id: str
) -> None:
    _store(session, _tasks())
    with respx.mock:
        route = respx.post(COMMENTS).respond(json={"id": "c"})
        response = await _call(app, "POST", f"/homework/{task_id}/answer", json={"text": "x"})
    assert response.status_code in (404, 422)
    assert not route.called
    assert session.get(HomeworkAnswerRow, task_id) is None


async def test_duplicate_answer_is_a_409_and_writes_nothing(app: FastAPI, session: Session) -> None:
    _store(session, _tasks())
    with respx.mock:
        route = respx.post(COMMENTS).respond(json={"id": "c9"})
        await _call(app, "POST", "/homework/10/answer", json={"text": "a"})
        response = await _call(app, "POST", "/homework/10/answer", json={"text": "b"})
    assert response.status_code == 409
    assert route.call_count == 1


async def test_answer_text_is_length_capped_and_required(app: FastAPI, session: Session) -> None:
    _store(session, _tasks())
    too_long = await _call(app, "POST", "/homework/10/answer", json={"text": "x" * 4001})
    empty = await _call(app, "POST", "/homework/10/answer", json={"text": ""})
    assert too_long.status_code == empty.status_code == 422


async def test_todoist_failure_is_a_502_and_not_recorded(app: FastAPI, session: Session) -> None:
    _store(session, _tasks())
    with respx.mock:
        respx.post(COMMENTS).respond(500)
        response = await _call(app, "POST", "/homework/10/answer", json={"text": "a"})
    assert response.status_code == 502
    assert session.get(HomeworkAnswerRow, "10") is None


async def test_relabelled_task_is_queued_again(app: FastAPI, session: Session) -> None:
    _store(session, _tasks())
    with respx.mock:
        respx.post(COMMENTS).respond(json={"id": "c9"})
        await _call(app, "POST", "/homework/10/answer", json={"text": "a"})
    relabelled = [{**t, "labels": []} if t["id"] == "10" else t for t in _tasks()]
    _store(session, relabelled)
    await _call(app, "GET", "/homework")  # label gone: the answer is forgotten
    _store(session, _tasks())
    again = await _call(app, "GET", "/homework")
    assert "10" in [t["id"] for t in again.json()["queue"]]


def test_migration_creates_and_drops_homework_answer(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    cols = {c["name"] for c in inspect(engine).get_columns("homework_answer")}
    assert cols == {"task_id", "answered_at", "comment_id"}
    try:
        command.downgrade(config, "0068")
        assert "homework_answer" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "homework_answer" in inspect(engine).get_table_names()
