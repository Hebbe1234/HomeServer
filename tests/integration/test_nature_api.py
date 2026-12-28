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

NOW = datetime(2026, 12, 1, 6, 0, tzinfo=UTC)  # Tuesday 07:00 local
LINE = "First Grus grus of the season: 4 logged, nearest 6 km away"


def _app(database_url: str, session: Session) -> FastAPI:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


def _week(
    species: str, monday: datetime, count: int, km: float, name_da: str | None = None
) -> Record:
    payload: dict[str, object] = {
        "species": species,
        "week": f"{monday:%G-W%V}",
        "count": count,
        "nearest_km": km,
    }
    if name_da:
        payload["name_da"] = name_da
    return Record("nature", "species_week", f"{species}-{monday:%G-W%V}", payload, monday)


def _seed(
    session: Session,
    fetched: datetime = NOW,
    evening_busy: bool = False,
    crane_da: str | None = None,
) -> None:
    repo = Repository(session)
    repo.upsert_record(_week("Grus grus", datetime(2026, 11, 23, tzinfo=UTC), 4, 6.0, crane_da))
    repo.upsert_record(_week("Parus major", datetime(2026, 11, 23, tzinfo=UTC), 9, 2.0))
    repo.upsert_record(_week("Parus major", datetime(2026, 10, 12, tzinfo=UTC), 9, 2.0))
    for species, count in (("Grus grus", 3), ("Parus major", 9)):
        repo.upsert_record(
            Record(
                "nature",
                "species_week_baseline",
                f"{species}-2025-W48",
                {"species": species, "year": 2025, "week": 48, "count": count},
                datetime(2025, 11, 24, tzinfo=UTC),
            )
        )
    repo.mark_success("nature", fetched)
    hours = [
        {"time": (NOW.replace(hour=16) + timedelta(hours=i)).strftime("%Y-%m-%dT%H:00"), "pct": 10}
        for i in range(5)
    ]
    repo.upsert_record(Record("weather", "current", "c", {"cloud_hours": hours}, NOW))
    events = []
    if evening_busy:
        events.append(
            {
                "id": "e1",
                "summary": "Dinner",
                "start": "2026-12-01T18:00:00+01:00",
                "end": "2026-12-01T20:00:00+01:00",
                "all_day": False,
            }
        )
    repo.upsert_record(Record("gcal", "event_snapshot", "s", {"events": events}, NOW))


async def _get(app: FastAPI) -> dict[str, object]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as client:
        response = await client.get("/nature")
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


async def test_nature_has_notable_top_species_and_a_day_note(
    database_url: str, session: Session
) -> None:
    _seed(session)
    body = await _get(_app(database_url, session))
    assert body["status"] == "ok"
    assert body["notable"] == LINE
    assert body["note"] == f"{LINE}, you are free this evening, clear sky expected"
    assert body["top_species"] == [
        {"species": "Parus major", "count": 9, "nearest_km": 2.0},
        {"species": "Grus grus", "count": 4, "nearest_km": 6.0},
    ]
    assert str(body["as_of"]).startswith("2026-12-01T06:00")


async def test_nature_prefers_the_danish_name_over_the_latin_one(
    database_url: str, session: Session
) -> None:
    _seed(session, crane_da="Trane")
    body = await _get(_app(database_url, session))
    assert (
        body["note"]
        == f"{LINE.replace('Grus grus', 'Trane')}, you are free this evening, clear sky expected"
    )
    top = {t["species"]: t for t in body["top_species"]}  # type: ignore[attr-defined]
    assert top["Grus grus"]["name_da"] == "Trane"
    assert "name_da" not in top["Parus major"]


async def test_nature_note_leaves_out_the_evening_hint_when_busy(
    database_url: str, session: Session
) -> None:
    _seed(session, evening_busy=True)
    body = await _get(_app(database_url, session))
    assert body["note"] == f"{LINE}, clear sky expected"


async def test_nature_is_absent_when_stale_beyond_14_days(
    database_url: str, session: Session
) -> None:
    _seed(session, fetched=NOW - timedelta(days=15))
    body = await _get(_app(database_url, session))
    assert body["status"] == "stale"
    assert body["note"] is None
    assert body["notable"] is None
    assert body["top_species"] == []


async def test_nature_is_unknown_without_data(database_url: str, session: Session) -> None:
    body = await _get(_app(database_url, session))
    assert body["status"] == "unknown"
    assert body["note"] is None
