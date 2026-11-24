from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.prices import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

DAY_START = datetime(2026, 11, 21, 23, 0, tzinfo=UTC)  # 2026-11-22 00:00 Copenhagen


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(DAY_START + timedelta(hours=10, minutes=30))


@pytest.fixture
def app(settings: Settings, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


def seed(session: Session, prices: list[float], first: datetime = DAY_START) -> None:
    repo = Repository(session)
    for i, p in enumerate(prices):
        at = first + timedelta(hours=i)
        repo.upsert_record(
            Record(
                "electricity", "spot_price", at.isoformat(), {"area": "DK1", "dkk_per_kwh": p}, at
            )
        )
    repo.mark_success("electricity", clock_now(first))
    session.flush()


def clock_now(first: datetime) -> datetime:
    return first + timedelta(hours=10)


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


async def test_404_when_no_data(app: FastAPI) -> None:
    response = await get(app, "/prices")

    assert response.status_code == 404
    assert response.json() == {"detail": "no price data yet"}


async def test_prices_for_today_with_cheapest_window(app: FastAPI, session: Session) -> None:
    seed(session, [1.0 + (h % 5) for h in range(24)] + [9.0] * 24)
    # lowest 3-hour average: hours 0..2 are 1,2,3; hours 5..7 are 1,2,3 too -> earliest wins.

    response = await get(app, "/prices?window=3")

    assert response.status_code == 200
    body = response.json()
    assert len(body["hours"]) == 24
    assert body["hours"][0] == {"start": "2026-11-22T00:00:00+01:00", "dkk_per_kwh": 1.0}
    assert body["current"]["start"] == "2026-11-22T10:00:00+01:00"
    assert body["cheapest"]["dkk_per_kwh"] == 1.0
    assert body["most_expensive"]["dkk_per_kwh"] == 5.0
    assert body["cheapest_window"] == {
        "start": "2026-11-22T00:00:00+01:00",
        "end": "2026-11-22T03:00:00+01:00",
        "average_dkk_per_kwh": 2.0,
    }
    assert body["window_hours"] == 3
    assert body["stale"] is False
    assert body["as_of"] == "2026-11-22T09:00:00Z"


async def test_other_day_and_no_data_for_day(app: FastAPI, session: Session) -> None:
    seed(session, [2.0] * 24 + [4.0] * 24)

    tomorrow = (await get(app, "/prices?day=2026-11-23")).json()
    far = await get(app, "/prices?day=2026-12-30")

    assert [h["dkk_per_kwh"] for h in tomorrow["hours"]] == [4.0] * 24
    assert tomorrow["current"] is None
    assert far.status_code == 200
    assert far.json()["hours"] == []
    assert far.json()["cheapest_window"] is None


async def test_window_validation(app: FastAPI) -> None:
    assert (await get(app, "/prices?window=0")).status_code == 422
    assert (await get(app, "/prices?window=7")).status_code == 422


async def test_stale_after_max_age(app: FastAPI, session: Session, clock: FixedClock) -> None:
    seed(session, [1.0] * 24)
    clock.advance(timedelta(hours=4))  # last success 09:00Z, now 14:30Z... > 180 min

    assert (await get(app, "/prices")).json()["stale"] is True


async def test_back_hours_widens_the_range(app: FastAPI, session: Session) -> None:
    seed(session, [1.0] * 24, DAY_START - timedelta(days=1))
    seed(session, [2.0] * 24)

    today_only = (await get(app, "/prices")).json()
    wide = (await get(app, "/prices?back_hours=48")).json()

    assert len(wide["hours"]) > len(today_only["hours"])
    assert (await get(app, "/prices?back_hours=0")).status_code == 422
