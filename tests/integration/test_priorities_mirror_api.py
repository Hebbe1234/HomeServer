from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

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
from tests.integration.test_mcp import connect

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
RULES = """
areas:
  work:
    keywords: [standup]
    todoist_labels: [job]
  reading:
    keywords: [book club]
    goal_ids: [GOAL]
  health:
    keywords: [therapy]
    private: true
"""


def _make(database_url: str, session: Session, rules: Path | None) -> FastAPI:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        timezone="UTC",
        priorities_file=str(rules) if rules else None,
    )
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    app.state.wish_log.record_in_background = app.state.wish_log.record
    return app


@pytest.fixture
def goal_id(session: Session) -> int:
    goal = Repository(session).add_goal(
        "Read more", "manual", 10, "books", date(2026, 1, 1), date(2026, 12, 31), NOW
    )
    session.flush()
    return goal.id


@pytest.fixture
def app(database_url: str, session: Session, goal_id: int, tmp_path: Path) -> Iterator[FastAPI]:
    rules = tmp_path / "rules.yaml"
    rules.write_text(RULES.replace("GOAL", str(goal_id)))
    app = _make(database_url, session, rules)
    yield app
    app.state.engine.dispose()


@pytest.fixture
def off_app(database_url: str, session: Session) -> Iterator[FastAPI]:
    app = _make(database_url, session, None)
    yield app
    app.state.engine.dispose()


def _seed(session: Session) -> None:
    repo = Repository(session)

    def event(eid: str, summary: str, start: str, end: str, all_day: bool = False) -> None:
        at = (
            datetime.fromisoformat(start)
            if not all_day
            else datetime.fromisoformat(start + "T00:00:00+00:00")
        )
        payload = {"id": eid, "summary": summary, "start": start, "end": end, "all_day": all_day}
        repo.upsert_record(Record("gcal", "event_history", f"{eid}@{start}", payload, at))

    event("a", "Standup", "2026-11-03T09:00:00+00:00", "2026-11-03T11:00:00+00:00")
    event("b", "Book club", "2026-11-10T19:00:00+00:00", "2026-11-10T21:30:00+00:00")
    event("c", "Dentist", "2026-11-12T08:00:00+00:00", "2026-11-12T09:00:00+00:00")
    event("d", "Therapy", "2026-11-13T08:00:00+00:00", "2026-11-13T10:00:00+00:00")
    event("e", "Holiday", "2026-11-14", "2026-11-15", all_day=True)
    event("f", "Standup", "2026-12-02T09:00:00+00:00", "2026-12-02T10:00:00+00:00")  # other month
    done = datetime(2026, 11, 5, 15, 0, tzinfo=UTC)
    repo.upsert_record(
        Record(
            "todoist",
            "task_completed",
            "t1@x",
            {"id": "t1", "content": "Invoices", "labels": ["job"], "duration_minutes": 90},
            done,
        )
    )
    repo.upsert_record(
        Record(
            "todoist",
            "task_completed",
            "t2@x",
            {"id": "t2", "content": "Stuff", "labels": []},
            done,
        )
    )
    session.flush()


async def _get(app: FastAPI, month: str | None = None) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as http:
        return await http.get("/priorities/mirror", params={"month": month} if month else {})


async def test_numbers_match_the_seeded_month(app: FastAPI, session: Session, goal_id: int) -> None:
    _seed(session)
    response = await _get(app, "2026-11")
    assert response.status_code == 200
    body = response.json()
    assert body["month"] == "2026-11"
    assert body["has_data"] is True
    assert body["hours"] == {"work": 3.5, "reading": 2.5}
    assert body["unmapped_hours"] == 1.0  # the dentist; therapy is private, the holiday all-day
    assert body["goal_linked_hours"] == 2.5
    assert body["tasks_without_hours"] == 1
    assert body["text"].startswith("In 2026-11 you set 1 goal around reading.")
    assert "work 3.5 h, reading 2.5 h, unmapped 1 h" in body["text"]
    assert "health" not in body["text"]


async def test_month_defaults_to_the_previous_month(app: FastAPI, session: Session) -> None:
    _seed(session)
    assert (await _get(app)).json()["month"] == "2026-11"


async def test_month_without_data_says_so(app: FastAPI) -> None:
    body = (await _get(app, "2026-10")).json()
    assert body["has_data"] is False
    assert body["text"] == "No calendar events or completed tasks are stored for 2026-10."
    assert body["hours"] == {}


async def test_bad_month_is_rejected(app: FastAPI) -> None:
    assert (await _get(app, "2026-13")).status_code == 422
    assert (await _get(app, "nonsense")).status_code == 422


async def test_feature_off_is_404(off_app: FastAPI) -> None:
    assert (await _get(off_app, "2026-11")).status_code == 404


async def test_mcp_tool_matches_rest(app: FastAPI, session: Session) -> None:
    _seed(session)
    rest = (await _get(app, "2026-11")).json()
    async with connect(app) as client:
        result = await client.call_tool("get_revealed_priorities", {"month": "2026-11"})
    assert result.is_error is False
    assert result.structured_content == rest


async def test_mcp_tool_feature_off_returns_empty_text(off_app: FastAPI) -> None:
    async with connect(off_app) as client:
        result = await client.call_tool("get_revealed_priorities", {"month": "2026-11"})
    assert result.is_error is False
    assert result.structured_content == {"enabled": False, "text": ""}


async def test_derived_completions_use_snapshot_durations(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    task = {
        "id": "9",
        "content": "Plan",
        "labels": ["job"],
        "duration_minutes": 30,
        "project_id": "p",
    }
    first = datetime(2026, 11, 20, 8, 0, tzinfo=UTC)
    repo.upsert_record(Record("todoist", "task_snapshot", "s1", {"tasks": [task]}, first))
    repo.upsert_record(
        Record("todoist", "task_snapshot", "s2", {"tasks": []}, first + timedelta(hours=1))
    )
    session.flush()
    body = (await _get(app, "2026-11")).json()
    assert body["hours"] == {"work": 0.5}
