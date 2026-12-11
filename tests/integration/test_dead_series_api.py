from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.dead_series_admin import make_dead_series_job, names_from_records, take_snapshot
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def seed_series(repo: Repository, sid: str, name: str, statuses: list[str]) -> None:
    n = len(statuses)
    for i, status in enumerate(statuses):
        start = NOW - timedelta(days=3 + 7 * (n - 1 - i))
        repo.upsert_record(
            Record(
                "gcal",
                "series_instance",
                f"{sid}-{i}",
                {
                    "id": f"{sid}-{i}",
                    "series_id": sid,
                    "original_start": start.isoformat(),
                    "start": start.isoformat(),
                    "status": status,
                    "summary": name,
                },
                start,
            )
        )


DYING = ["confirmed", "cancelled", "confirmed", "cancelled", "cancelled"]


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        todoist_token=SecretStr("tok"),
    )
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


async def call(app: FastAPI, method: str, url: str, **kw: object) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, url, **kw)  # type: ignore[arg-type]


def test_names_from_records_uses_latest_summary() -> None:
    def rec(i: int, summary: object) -> Record:
        at = NOW + timedelta(days=i)
        return Record("gcal", "series_instance", str(i), {"series_id": "g", "summary": summary}, at)

    assert names_from_records([rec(0, "Old"), rec(1, "Thursday Gym"), rec(2, None)]) == {
        "g": "Thursday Gym"
    }


def test_snapshot_stores_candidates_weekly(session: Session) -> None:
    repo = Repository(session)
    seed_series(repo, "gym", "Thursday Gym", DYING)
    assert take_snapshot(repo, NOW) is True
    assert take_snapshot(repo, NOW + timedelta(days=3)) is False
    assert take_snapshot(repo, NOW + timedelta(days=7)) is True


async def test_job_swallows_errors(session: Session) -> None:
    class Boom:
        def __enter__(self) -> Repository:
            raise RuntimeError("db down")

        def __exit__(self, *a: object) -> None:
            return None

    await make_dead_series_job(lambda: Boom(), FixedClock(NOW))()  # type: ignore[arg-type, return-value]


async def test_get_lists_candidates_from_the_latest_snapshot(
    app: FastAPI, session: Session
) -> None:
    repo = Repository(session)
    assert (await call(app, "GET", "/dead-series")).json() == {"candidates": []}
    seed_series(repo, "gym", "Thursday Gym", DYING)
    take_snapshot(repo, NOW)
    [c] = (await call(app, "GET", "/dead-series")).json()["candidates"]
    assert c["series_id"] == "gym" and c["name"] == "Thursday Gym"
    assert c["bad"] == 3 and c["window"] == 5
    assert c["evidence"].startswith("Thursday Gym: 3 of the last 5 cancelled")


async def test_end_creates_one_todoist_task_and_is_idempotent(
    app: FastAPI, session: Session
) -> None:
    repo = Repository(session)
    seed_series(repo, "gym", "Thursday Gym", DYING)
    take_snapshot(repo, NOW)
    with respx.mock() as mock:
        route = mock.post("https://api.todoist.com/api/v1/tasks").mock(
            return_value=httpx.Response(200, json={"id": "t1"})
        )
        first = await call(app, "POST", "/dead-series/gym/answer", json={"answer": "end"})
        second = await call(app, "POST", "/dead-series/gym/answer", json={"answer": "end"})
    assert first.status_code == 204 and second.status_code == 204
    assert route.call_count == 1
    assert b"End series: Thursday Gym" in route.calls[0].request.content
    assert repo.list_series_answers()["gym"][0] == "end"
    # Answered series leave the pending list.
    assert (await call(app, "GET", "/dead-series")).json() == {"candidates": []}


async def test_fortnightly_creates_a_task(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    seed_series(repo, "gym", "Thursday Gym", DYING)
    take_snapshot(repo, NOW)
    with respx.mock() as mock:
        route = mock.post("https://api.todoist.com/api/v1/tasks").mock(
            return_value=httpx.Response(200, json={"id": "t1"})
        )
        resp = await call(app, "POST", "/dead-series/gym/answer", json={"answer": "fortnightly"})
    assert resp.status_code == 204 and route.call_count == 1
    assert b"fortnightly" in route.calls[0].request.content


async def test_keep_only_silences(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    seed_series(repo, "gym", "Thursday Gym", DYING)
    take_snapshot(repo, NOW)
    with respx.mock(assert_all_called=False) as mock:
        route = mock.post("https://api.todoist.com/api/v1/tasks")
        resp = await call(app, "POST", "/dead-series/gym/answer", json={"answer": "keep"})
    assert resp.status_code == 204 and route.call_count == 0
    assert repo.list_series_answers()["gym"][0] == "keep"


async def test_todoist_failure_stores_nothing(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    seed_series(repo, "gym", "Thursday Gym", DYING)
    take_snapshot(repo, NOW)
    with respx.mock() as mock:
        mock.post("https://api.todoist.com/api/v1/tasks").mock(return_value=httpx.Response(500))
        resp = await call(app, "POST", "/dead-series/gym/answer", json={"answer": "end"})
    assert resp.status_code == 502
    assert repo.list_series_answers() == {}


async def test_validation(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    seed_series(repo, "gym", "Thursday Gym", DYING)
    take_snapshot(repo, NOW)
    assert (
        await call(app, "POST", "/dead-series/gym/answer", json={"answer": "maybe"})
    ).status_code == 422
    assert (
        await call(app, "POST", "/dead-series/nope/answer", json={"answer": "keep"})
    ).status_code == 404
