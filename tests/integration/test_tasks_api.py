from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

T0 = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(T0 + timedelta(minutes=5))


@pytest.fixture
def app(database_url: str, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        todoist_token=SecretStr("tok"),
    )
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


def _store(session: Session, observed_at: datetime, tasks: list[dict[str, object]]) -> None:
    repo = Repository(session)
    repo.upsert_record(
        Record("todoist", "task_snapshot", observed_at.isoformat(), {"tasks": tasks}, observed_at)
    )
    session.flush()


def _task(task_id: str, due: str | None, priority: int) -> dict[str, object]:
    return {
        "id": task_id,
        "content": f"task {task_id}",
        "due": due,
        "priority": priority,
        "project_id": "p",
    }


async def get_tasks(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/tasks")


async def test_tasks_404_when_empty(app: FastAPI) -> None:
    response = await get_tasks(app)

    assert response.status_code == 404
    assert response.json() == {"detail": "no task data yet"}


async def test_tasks_fresh_snapshot_with_as_of(app: FastAPI, session: Session) -> None:
    _store(session, T0, [_task("1", "2026-11-23", 2)])

    response = await get_tasks(app)

    assert response.status_code == 200
    assert response.json() == {
        "tasks": [
            {
                "id": "1",
                "content": "task 1",
                "due": "2026-11-23",
                "priority": 2,
                "project_id": "p",
            }
        ],
        "as_of": "2026-11-22T10:00:00Z",
        "stale": False,
    }


async def test_tasks_latest_snapshot_wins(app: FastAPI, session: Session) -> None:
    _store(session, T0 - timedelta(minutes=15), [_task("old", None, 1)])
    _store(session, T0, [_task("new", None, 1)])

    body = (await get_tasks(app)).json()

    assert [t["id"] for t in body["tasks"]] == ["new"]


async def test_tasks_stale_after_max_age(app: FastAPI, session: Session, clock: FixedClock) -> None:
    _store(session, T0, [_task("1", None, 1)])
    clock.advance(timedelta(minutes=41))  # 46 minutes after as_of, limit is 45

    assert (await get_tasks(app)).json()["stale"] is True


async def test_tasks_ordered_by_due_then_priority(app: FastAPI, session: Session) -> None:
    _store(
        session,
        T0,
        [_task("nodue", None, 4), _task("b", "2026-11-24", 1), _task("a", "2026-11-23", 1)],
    )

    body = (await get_tasks(app)).json()

    assert [t["id"] for t in body["tasks"]] == ["a", "b", "nodue"]
