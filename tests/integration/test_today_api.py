from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo as films_repo
from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.models import HomeworkAnswerRow
from homeserver.store.repo import Repository
from homeserver.tripwires import create_tripwire
from tests.helpers import FixedClock

T0 = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)  # 11:00 in Copenhagen


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(T0 + timedelta(minutes=5))


@pytest.fixture
def app(database_url: str, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        google_client_id="cid",
        google_client_secret=SecretStr("secret"),
    )
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


def store(session: Session, source: str, kind: str, payload: dict[str, object]) -> None:
    Repository(session).upsert_record(Record(source, kind, T0.isoformat(), payload, T0))
    session.flush()


async def get_today(app: FastAPI, query: str = "") -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(f"/today{query}")


async def test_today_with_no_data_is_an_empty_day_not_an_error(app: FastAPI) -> None:
    response = await get_today(app)

    assert response.status_code == 200
    body = response.json()
    assert body["date"] == "2026-11-22"
    assert body["in_window"] is True
    assert body["items"] == [] and body["tomorrow_preview"] == [] and body["weather"] is None
    assert {k: v["available"] for k, v in body["sources"].items()} == {
        "weather": False,
        "todoist": False,
        "gcal": False,
    }


async def test_today_merges_events_tasks_and_weather(app: FastAPI, session: Session) -> None:
    store(
        session,
        "gcal",
        "event_snapshot",
        {
            "events": [
                {
                    "id": "e1",
                    "summary": "Padel",
                    "start": "2026-11-22T20:30:00+01:00",
                    "end": "2026-11-22T21:30:00+01:00",
                    "all_day": False,
                }
            ]
        },
    )
    store(
        session,
        "todoist",
        "task_snapshot",
        {
            "tasks": [
                {
                    "id": "t1",
                    "content": "Book train",
                    "due": "2026-11-22",
                    "priority": 2,
                    "project_id": "p",
                }
            ]
        },
    )
    store(
        session,
        "weather",
        "current",
        {"temperature_c": 7.4, "wind_kmh": 12.6, "weather_code": 61},
    )

    body = (await get_today(app)).json()

    assert [(i["kind"], i["id"], i["group"], i["state"]) for i in body["items"]] == [
        ("event", "e1", "timed", "upcoming"),
        ("task", "t1", "anytime", None),
    ]
    assert body["items"][0]["start"] == "2026-11-22T20:30:00+01:00"
    assert body["weather"] == {
        "temperature_c": 7.4,
        "wind_kmh": 12.6,
        "weather_code": 61,
        "as_of": "2026-11-22T10:00:00Z",
        "stale": False,
    }
    assert body["sources"]["gcal"] == {
        "available": True,
        "as_of": "2026-11-22T10:00:00Z",
        "stale": False,
        "muted": False,
    }


async def test_today_reports_a_stale_source_without_hiding_its_items(
    app: FastAPI, session: Session, clock: FixedClock
) -> None:
    store(
        session,
        "todoist",
        "task_snapshot",
        {
            "tasks": [
                {"id": "t1", "content": "x", "due": "2026-11-22", "priority": 1, "project_id": "p"}
            ]
        },
    )
    clock.advance(timedelta(minutes=41))  # 46 minutes old, the limit is 45

    body = (await get_today(app)).json()

    assert body["sources"]["todoist"]["stale"] is True
    assert [i["id"] for i in body["items"]] == ["t1"]


async def test_today_other_day_and_outside_the_window(app: FastAPI) -> None:
    tomorrow = (await get_today(app, "?date=2026-11-23")).json()
    assert (
        tomorrow["date"] == "2026-11-23"
        and tomorrow["in_window"] is True
        and tomorrow["weather"] is None
    )

    outside = (await get_today(app, "?date=2026-12-30")).json()
    assert outside["in_window"] is False and outside["items"] == []


async def test_today_rejects_a_bad_date(app: FastAPI) -> None:
    assert (await get_today(app, "?date=tomorrow")).status_code == 422


async def test_today_hides_tasks_labelled_gemt_but_a_blank_setting_shows_them(
    app: FastAPI, session: Session
) -> None:
    tasks = [
        {
            "id": "h",
            "content": "Stop",
            "due": "2026-11-20",
            "priority": 1,
            "project_id": "p",
            "labels": ["gemt"],
        },
        {"id": "s", "content": "Shown", "due": "2026-11-22", "priority": 1, "project_id": "p"},
    ]
    store(session, "todoist", "task_snapshot", {"tasks": tasks})

    assert [i["id"] for i in (await get_today(app)).json()["items"]] == ["s"]

    app.state.settings = app.state.settings.model_copy(update={"todoist_hidden_label": ""})
    assert [i["id"] for i in (await get_today(app)).json()["items"]] == ["h", "s"]


async def test_today_marks_tasks_the_hub_made_with_the_hub_label(
    app: FastAPI, session: Session
) -> None:
    tasks = [
        {
            "id": "a",
            "content": "Hub made",
            "due": "2026-11-22",
            "priority": 1,
            "project_id": "p",
            "labels": ["hub"],
        },
        {"id": "b", "content": "Mine", "due": "2026-11-22", "priority": 1, "project_id": "p"},
    ]
    store(session, "todoist", "task_snapshot", {"tasks": tasks})

    items = {i["id"]: i for i in (await get_today(app)).json()["items"]}
    assert items["a"]["hub"] is True and items["b"]["hub"] is False


async def test_today_flags_tasks_with_a_homework_answer(app: FastAPI, session: Session) -> None:
    tasks = [
        {"id": "a", "content": "Find tyres", "due": "2026-11-22", "priority": 1, "project_id": "p"},
        {"id": "b", "content": "Mine", "due": "2026-11-22", "priority": 1, "project_id": "p"},
    ]
    store(session, "todoist", "task_snapshot", {"tasks": tasks})
    session.add(HomeworkAnswerRow(task_id="a", answered_at=T0, comment_id="c1"))
    session.flush()

    items = {i["id"]: i for i in (await get_today(app)).json()["items"]}
    assert items["a"]["homework_ready"] is True and items["b"]["homework_ready"] is False


async def test_today_lists_fired_tripwires_until_shown(app: FastAPI, session: Session) -> None:
    app.dependency_overrides[films_repo] = lambda: Repository(session)
    repo = Repository(session)
    pred = {"source": "fuel", "field": "petrol_dkk_per_liter", "comparator": "<", "threshold": 13}
    t = create_tripwire(repo, "petrol cheap", pred, False, T0)
    create_tripwire(repo, "not fired", pred, False, T0)
    repo.fire_tripwire(t.id, T0, 12.5, timedelta(hours=24))
    session.flush()

    body = (await get_today(app)).json()
    assert [(x["id"], x["text"], x["fired_value"]) for x in body["tripwires"]] == [
        (t.id, "petrol cheap", 12.5)
    ]
    assert (await get_today(app, "?date=2026-11-23")).json()["tripwires"] == []

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        assert (await client.post(f"/tripwires/{t.id}/shown")).status_code == 204
        assert (await client.post("/tripwires/9999/shown")).status_code == 404
    assert (await get_today(app)).json()["tripwires"] == []
