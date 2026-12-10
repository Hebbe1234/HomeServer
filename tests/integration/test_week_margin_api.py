from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.price_seed import seed_price_plans

NOW = datetime(2026, 12, 6, 18, 0, tzinfo=UTC)  # a Sunday evening


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


async def _get(app: FastAPI) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as http:
        return await http.get("/week-margin")


async def test_without_any_data_has_empty_lists_not_an_error(app: FastAPI) -> None:
    response = await _get(app)
    assert response.status_code == 200
    body = response.json()
    assert len(body["days"]) == 7
    assert body["total_minutes"] == 7 * 14 * 60 - 5 * 180  # default commute windows on weekdays
    assert body["baseline_minutes"] is None
    assert body["squeezed"] is None
    assert body["blockers"] == []
    assert body["candidates"] == []


def _seed(session: Session) -> None:
    repo = Repository(session)
    for n, due in enumerate(["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]):
        task = {"id": "1", "content": "Sort photos", "due": due, "priority": 1, "project_id": "p"}
        at = NOW - timedelta(days=4 - n)
        repo.upsert_record(Record("todoist", "task_snapshot", f"s{n}", {"tasks": [task]}, at))
    for n in range(4):
        at = NOW - timedelta(days=60 + 42 * n)
        ev = {"id": f"h{n}", "summary": "Haircut", "start": at.isoformat(), "all_day": False}
        repo.upsert_record(Record("gcal", "event_history", f"h{n}", ev, at))
    start = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)
    events = [
        {
            "id": "e1",
            "summary": "Haircut",
            "start": start.isoformat(),
            "end": (start + timedelta(hours=2)).isoformat(),
            "all_day": False,
        }
    ]
    repo.upsert_record(Record("gcal", "event_snapshot", "snap", {"events": events}, NOW))
    session.flush()


async def test_candidates_from_graveyard_and_skipped_rhythm(app: FastAPI, session: Session) -> None:
    _seed(session)
    body = (await _get(app)).json()
    assert [(c["kind"], c["title"]) for c in body["candidates"]] == [
        ("event", "Haircut"),
        ("task", "Sort photos"),
    ]
    assert body["candidates"][0]["day"] == "2026-12-08"
    assert next(b["title"] for b in body["blockers"]) == "Haircut"
    assert body["total_minutes"] == 7 * 14 * 60 - 5 * 180 - 120


async def test_plans_line_only_when_an_upcoming_event_has_a_price_tag(
    app: FastAPI, session: Session
) -> None:
    assert (await _get(app)).json()["plans_line"] is None

    seed_price_plans(Repository(session), NOW)
    session.flush()

    assert (await _get(app)).json()["plans_line"] == "Plans ~300 kr, Eating out has 600 left"


async def test_plans_line_is_null_without_the_upcoming_event(
    app: FastAPI, session: Session
) -> None:
    seed_price_plans(Repository(session), NOW, with_events=False)
    session.flush()

    assert (await _get(app)).json()["plans_line"] is None
