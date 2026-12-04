from datetime import UTC, datetime, timedelta

import httpx
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)


def _app(database_url: str, session: Session) -> FastAPI:
    app = create_app(
        Settings(database_url=database_url, home_lat=55.68, home_lon=12.57), clock=FixedClock(NOW)
    )
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


async def test_wish_log_endpoint(database_url: str, session: Session) -> None:
    repo = Repository(session)
    for days, outcome in ((1, "empty"), (2, "error"), (3, "ok")):
        repo.add_wish_event(NOW - timedelta(days=days), "tool", "get_x", outcome, 5, None)
    session.flush()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=_app(database_url, session)), base_url="http://localhost"
    ) as client:
        response = await client.get("/wish-log")
    assert response.status_code == 200
    body = response.json()
    assert body["gaps"] == [
        {
            "kind": "tool",
            "name": "get_x",
            "gaps": 2,
            "last_seen": (NOW - timedelta(days=1)).isoformat(),
            "counts": {"ok": 1, "empty": 1, "error": 1, "stale": 0},
        }
    ]
    assert body["silently_broken"] == []
