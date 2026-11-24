from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.fuel import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)


@pytest.fixture
def app(settings: Settings, session: Session) -> Iterator[FastAPI]:
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


def seed(session: Session, days_back: list[int]) -> None:
    repo = Repository(session)
    for d in days_back:
        at = NOW - timedelta(days=d)
        repo.upsert_record(
            Record(
                "fuel",
                "petrol_price",
                f"394-{at.date()}",
                {"station_id": 394, "label": "Ny Kærvej, Aalborg", "dkk_per_liter": 15 + d / 10},
                at,
            )
        )
    repo.mark_success("fuel", NOW)
    session.flush()


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


async def test_404_without_data(app: FastAPI) -> None:
    assert (await get(app, "/fuel")).status_code == 404


async def test_last_14_days_and_current(app: FastAPI, session: Session) -> None:
    seed(session, [30, 5, 1, 0])

    body = (await get(app, "/fuel")).json()

    assert [d["day"] for d in body["days"]] == ["2026-11-19", "2026-11-23", "2026-11-24"]
    assert body["current"] == {"day": "2026-11-24", "dkk_per_liter": 15.0}
    assert body["label"] == "Ny Kærvej, Aalborg"
    assert body["stale"] is False


async def test_days_parameter_is_validated_and_narrows(app: FastAPI, session: Session) -> None:
    seed(session, [5, 1, 0])

    assert len((await get(app, "/fuel?days=2")).json()["days"]) == 2
    assert (await get(app, "/fuel?days=0")).status_code == 422
    assert (await get(app, "/fuel?days=61")).status_code == 422
