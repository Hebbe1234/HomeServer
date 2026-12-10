from datetime import UTC, datetime, timedelta

import httpx
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 10, 8, 0, tzinfo=UTC)  # Thursday 09:00 local
MAC = "aa:bb:cc:dd:ee:01"


def _app(database_url: str, session: Session, **extra: object) -> FastAPI:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        presence_device_macs=MAC,
        **extra,  # type: ignore[arg-type]
    )
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


async def _get(app: FastAPI) -> dict[str, object]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as client:
        response = await client.get("/pocket")
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


def _seed_presence(session: Session) -> None:
    """Mon-Wed away 07:30-16:30 local (06:30-15:30 UTC)."""
    repo = Repository(session)
    for day in (7, 8, 9):
        base = datetime(2026, 12, day, tzinfo=UTC)
        for i, (hours, online) in enumerate(((0, True), (6.5, False), (15.5, True))):
            repo.upsert_record(
                Record(
                    "network",
                    "presence_change",
                    f"{day}-{i}",
                    {"mac": MAC, "online": online},
                    base + timedelta(hours=hours),
                )
            )


def _seed_calendar(session: Session) -> None:
    ev = {
        "id": "e1",
        "summary": "Meeting",
        "start": "2026-12-10T10:00:00+01:00",
        "end": "2026-12-10T15:00:00+01:00",
        "all_day": False,
    }
    Repository(session).upsert_record(Record("gcal", "event_snapshot", "s", {"events": [ev]}, NOW))


def _seed_forecast(session: Session, hour_utc: int) -> None:
    hours = [
        {
            "time": f"2026-12-10T{h:02d}:00",
            "temp_c": 5.0,
            "precip_mm": 1.5,
            "wind_kmh": 10.0,
        }
        for h in range(6, 20)
    ]
    Repository(session).upsert_record(
        Record(
            "weather_forecast",
            "forecast_snapshot",
            "best_match",
            {"model": "best_match", "hours": hours},
            NOW,
        )
    )


def _seed_rest(session: Session) -> None:
    repo = Repository(session)
    loans = [
        {"id": "l1", "title": "Bog A", "due": "2026-12-11"},
        {"id": "l2", "title": "Far away", "due": "2026-12-30"},
    ]
    repo.upsert_record(
        Record("library", "library_snapshot", "s", {"loans": loans, "reservations": []}, NOW)
    )
    tasks = [
        {
            "id": "t1",
            "content": "Post parcel",
            "priority": 1,
            "project_id": "p",
            "labels": ["Errand"],
        },
        {
            "id": "t2",
            "content": "Hidden",
            "priority": 1,
            "project_id": "p",
            "labels": ["errand", "gemt"],
        },
        {"id": "t3", "content": "Other", "priority": 1, "project_id": "p", "labels": []},
    ]
    repo.upsert_record(Record("todoist", "task_snapshot", "s", {"tasks": tasks}, NOW))
    person = repo.add_person("Ida", 12, 10, 1990, None, NOW)
    repo.add_gift_idea(person.id, "Book of poems", NOW)


async def test_pocket_without_any_data_uses_the_fallbacks(
    database_url: str, session: Session
) -> None:
    body = await _get(_app(database_url, session))
    assert body["items"] == []
    assert str(body["leave_by"]).startswith("2026-12-10T08:00:00")
    assert str(body["show_from"]).startswith("2026-12-10T07:15:00")
    assert str(body["return_time"]).startswith("2026-12-10T17:00:00")
    assert body["leave_by_source"] == "fallback"
    assert body["return_time_source"] == "fallback"


async def test_pocket_always_list_comes_from_settings(database_url: str, session: Session) -> None:
    body = await _get(_app(database_url, session, pocket_always="keys, wallet"))
    assert body["items"] == [
        {"kind": "always", "text": "keys", "reason": "always carry"},
        {"kind": "always", "text": "wallet", "reason": "always carry"},
    ]


async def test_pocket_gathers_every_source(database_url: str, session: Session) -> None:
    _seed_presence(session)
    _seed_calendar(session)
    _seed_forecast(session, 14)
    _seed_rest(session)
    body = await _get(_app(database_url, session, pocket_always="keys"))
    assert [(i["kind"], i["text"]) for i in body["items"]] == [  # type: ignore[attr-defined]
        ("return", "Return Bog A"),
        ("weather", "Umbrella"),
        ("weather", "Jacket"),
        ("gift", "Book of poems"),
        ("errand", "Post parcel"),
        ("always", "keys"),
    ]
    assert body["return_time_source"] == "calendar"
    assert str(body["return_time"]).startswith("2026-12-10T15:00:00")
    assert body["leave_by_source"] == "presence"
    assert str(body["leave_by"]).startswith("2026-12-10T07:30:00")
    assert str(body["show_from"]).startswith("2026-12-10T06:45:00")


async def test_return_time_falls_back_to_the_usual_away_interval(
    database_url: str, session: Session
) -> None:
    _seed_presence(session)
    body = await _get(_app(database_url, session))
    assert body["return_time_source"] == "presence"
    assert str(body["return_time"]).startswith("2026-12-10T16:30:00")


async def test_a_source_without_data_contributes_nothing(
    database_url: str, session: Session
) -> None:
    _seed_forecast(session, 14)  # forecast alone, no calendar: return 17:00 local
    body = await _get(_app(database_url, session))
    kinds = [i["kind"] for i in body["items"]]  # type: ignore[attr-defined]
    assert kinds == ["weather", "weather"]
