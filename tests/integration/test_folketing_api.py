from datetime import UTC, datetime

import httpx
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 24, 6, 0, tzinfo=UTC)


def _app(database_url: str, session: Session) -> FastAPI:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


async def _get(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/folketing")


def _seed(session: Session) -> None:
    repo = Repository(session)
    for bill_id, day, status in ((1, 10, "Anmeldt"), (2, 20, "Fremsat")):
        at = datetime(2026, 12, day, tzinfo=UTC)
        payload = {
            "id": bill_id,
            "number": f"L {bill_id}",
            "title": f"Lov {bill_id}",
            "status": status,
            "status_id": 11,
            "next_vote": "2026-12-30" if bill_id == 2 else None,
            "matched_topics": ["elafgift"],
            "changed_at": at.isoformat(),
        }
        repo.upsert_record(Record("folketing", "bill", str(bill_id), payload, at))
        repo.upsert_record(Record("folketing", "stage_change", f"{bill_id}:a", payload, at))
    repo.mark_success("folketing", NOW)


async def test_empty_list_before_any_data(database_url: str, session: Session) -> None:
    response = await _get(_app(database_url, session))

    assert response.status_code == 200
    assert response.json() == {"bills": [], "as_of": None}


async def test_lists_bills_newest_change_first_with_history(
    database_url: str, session: Session
) -> None:
    _seed(session)

    body = (await _get(_app(database_url, session))).json()

    assert [b["title"] for b in body["bills"]] == ["Lov 2", "Lov 1"]
    first = body["bills"][0]
    assert first["next_vote"] == "2026-12-30"
    assert first["matched_topics"] == ["elafgift"]
    assert first["history"][0]["status"] == "Fremsat"
    assert body["as_of"] is not None
