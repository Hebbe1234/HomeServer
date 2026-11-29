from datetime import UTC, datetime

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

SEEN = datetime(2026, 12, 1, 6, 0, tzinfo=UTC)


def _app(database_url: str, session: Session, now: datetime) -> FastAPI:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(now))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


@pytest.fixture
def seeded(session: Session) -> Session:
    repo = Repository(session)
    trip = {"id": "1", "summary": "Ferie", "start": "2026-12-10", "end": "2026-12-15"}
    repo.upsert_record(
        Record("gcal", "event_snapshot", "s", {"events": [{**trip, "all_day": True}]}, SEEN)
    )
    loans = [
        {"id": "l1", "title": "Bog A", "due": "2026-12-12"},
        {"id": "l2", "title": "Bog B", "due": "2026-12-14"},
    ]
    repo.upsert_record(
        Record("library", "library_snapshot", "s", {"loans": loans, "reservations": []}, SEEN)
    )
    tasks = [
        {"id": "t1", "content": "Pay bill", "due": "2026-12-11", "priority": 1, "project_id": "p"},
        {"id": "t2", "content": "Old", "due": "2026-12-01", "priority": 1, "project_id": "p"},
    ]
    repo.upsert_record(Record("todoist", "task_snapshot", "s", {"tasks": tasks}, SEEN))
    repo.upsert_record(
        Record(
            "weather",
            "current",
            "c",
            {"temperature_c": 4.0, "wind_kmh": 9.0, "weather_code": 3},
            SEEN,
        )
    )
    session.flush()
    return session


async def get(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/reentry")


async def test_none_without_data(database_url: str, session: Session) -> None:
    app = _app(database_url, session, datetime(2026, 12, 1, 12, 0, tzinfo=UTC))
    body = (await get(app)).json()
    app.state.engine.dispose()
    assert body["state"] == "none"
    assert body["window"] is None and body["before"] is None and body["back"] is None


async def test_before_card(database_url: str, seeded: Session) -> None:
    app = _app(database_url, seeded, datetime(2026, 12, 8, 12, 0, tzinfo=UTC))
    body = (await get(app)).json()
    app.state.engine.dispose()
    assert body["state"] == "before"
    assert body["window"]["title"] == "Ferie"
    before = body["before"]
    assert [e["title"] for e in before["loans"]] == ["Bog A", "Bog B"]
    assert [e["title"] for e in before["tasks"]] == ["Pay bill"]
    assert before["weather"] == {"temperature_c": 4.0, "weather_code": 3}
    assert body["back"] is None


async def test_away_has_no_card(database_url: str, seeded: Session) -> None:
    app = _app(database_url, seeded, datetime(2026, 12, 12, 12, 0, tzinfo=UTC))
    body = (await get(app)).json()
    app.state.engine.dispose()
    assert body["state"] == "away"
    assert body["before"] is None and body["back"] is None


async def test_back_card_is_light_on_day_one(database_url: str, seeded: Session) -> None:
    app = _app(database_url, seeded, datetime(2026, 12, 15, 12, 0, tzinfo=UTC))
    body = (await get(app)).json()
    app.state.engine.dispose()
    assert body["state"] == "back" and body["day_one"] is True
    back = body["back"]
    assert [e["title"] for e in back["lines"]] == ["Bog A", "Bog B"]
    assert back["hidden_overdue"] == 2  # both tasks are overdue by now
    assert "Old" in [e["title"] for e in back["show_all"]]
    assert "Old" not in [e["title"] for e in back["lines"]]


async def test_openapi_documents_the_response_model(database_url: str, session: Session) -> None:
    app = _app(database_url, session, SEEN)
    schema = app.openapi()
    app.state.engine.dispose()
    ref = schema["paths"]["/reentry"]["get"]["responses"]["200"]["content"]["application/json"]
    assert ref["schema"]["$ref"].endswith("/ReentryOut")
    assert set(schema["components"]["schemas"]["ReentryOut"]["properties"]) == {
        "state",
        "window",
        "day_one",
        "before",
        "back",
    }
