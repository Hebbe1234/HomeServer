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

NOW = datetime(2026, 12, 1, 6, 0, tzinfo=UTC)  # 07:00 local
SOUTH = "south:150-210@3"


def _app(database_url: str, session: Session, windows: str = SOUTH) -> FastAPI:
    settings = Settings(
        database_url=database_url, home_lat=55.68, home_lon=12.57, sun_windows=windows
    )
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


def _seed(session: Session, dni: float = 400.0, busy: bool = False, hours: bool = True) -> None:
    repo = Repository(session)
    payload: dict[str, object] = {"temperature_c": 2.0, "wind_kmh": 5.0, "weather_code": 0}
    if hours:
        payload["sun_hours"] = [
            {
                "time": (datetime(2026, 12, 1, tzinfo=UTC) + timedelta(hours=h)).isoformat(),
                "dni": dni if 9 <= h <= 12 else 0.0,
                "direct": 100.0,
                "sunshine_s": 3600.0,
            }
            for h in range(24)
        ]
    repo.upsert_record(Record("weather", "current", "c", payload, NOW))
    if busy:
        ev = {
            "id": "e1",
            "summary": "Work",
            "start": "2026-12-01T08:00:00+00:00",
            "end": "2026-12-01T15:00:00+00:00",
            "all_day": False,
        }
        repo.upsert_record(Record("gcal", "event_snapshot", "s", {"events": [ev]}, NOW))


async def _get(app: FastAPI) -> dict[str, object]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as client:
        response = await client.get("/sun-patch")
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


async def test_feature_off_returns_empty(database_url: str, session: Session) -> None:
    _seed(session)
    body = await _get(_app(database_url, session, windows=""))
    assert body == {"status": "off", "patches": [], "text": None}


async def test_without_stored_sunlight_status_is_unknown(
    database_url: str, session: Session
) -> None:
    _seed(session, hours=False)
    body = await _get(_app(database_url, session))
    assert body == {"status": "unknown", "patches": [], "text": None}


async def test_grey_day_returns_no_patches(database_url: str, session: Session) -> None:
    _seed(session, dni=50.0)
    body = await _get(_app(database_url, session))
    assert body == {"status": "none", "patches": [], "text": None}


async def test_sunny_day_patch_overlapping_free_time_is_free(
    database_url: str, session: Session
) -> None:
    _seed(session)
    body = await _get(_app(database_url, session))
    assert body["status"] == "ok"
    patches = body["patches"]
    assert isinstance(patches, list) and len(patches) == 1
    patch = patches[0]
    assert patch["window"] == "south"
    assert patch["free"] is True
    assert patch["free_minutes"] == patch["minutes"]
    assert patch["free_from"] == patch["starts_at"]
    assert patch["free_until"] == patch["ends_at"]
    # Local 10:00-14:00 carries the sunlight (UTC 09-12), so the patch lies inside it.
    start = datetime.fromisoformat(patch["starts_at"])
    end = datetime.fromisoformat(patch["ends_at"])
    assert (
        datetime(2026, 12, 1, 9, tzinfo=UTC) <= start < end <= datetime(2026, 12, 1, 13, tzinfo=UTC)
    )
    assert patch["minutes"] >= 100
    text = body["text"]
    assert isinstance(text, str) and text.startswith("Sun in the south ")


async def test_patch_inside_a_meeting_is_not_free(database_url: str, session: Session) -> None:
    _seed(session, busy=True)
    body = await _get(_app(database_url, session))
    patches = body["patches"]
    assert isinstance(patches, list) and len(patches) == 1
    assert patches[0]["free"] is False
    assert patches[0]["free_minutes"] == 0
    assert patches[0]["free_from"] is None
    assert body["text"] is None
