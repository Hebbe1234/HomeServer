from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.garmin_sleep import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import get_sleep
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def app(settings: Settings, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


async def get(app: FastAPI, path: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(path)


def summary(session: Session, day: str, sleep_seconds: int | None) -> None:
    Repository(session).upsert_record(
        Record(
            "garmin",
            "daily_summary",
            day,
            {"day": day, "sleep_seconds": sleep_seconds, "resting_hr": 50, "steps": 9000},
            datetime.fromisoformat(day).replace(tzinfo=ZoneInfo("Europe/Copenhagen")),
        )
    )


def seed(session: Session) -> None:
    summary(session, "2026-11-25", 27000)  # 7.5 h
    summary(session, "2026-11-24", None)  # no sleep value
    summary(session, "2026-11-22", 24840)  # 6.9 h; 2026-11-23 has no summary
    summary(session, "2026-11-01", 28800)  # outside 4 days
    Repository(session).mark_success("garmin", NOW - timedelta(hours=1))


def test_query_days_oldest_first_with_nulls(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)

    result = get_sleep(Repository(session), settings, clock, 4)

    assert [(d.day, d.sleep_hours) for d in result.days] == [
        ("2026-11-22", 6.9),
        ("2026-11-23", None),
        ("2026-11-24", None),
        ("2026-11-25", 7.5),
    ]
    assert result.as_of == NOW - timedelta(hours=1)
    assert result.stale is False


def test_query_default_is_seven_days_and_stale_flag(settings: Settings, session: Session) -> None:
    seed(session)
    later = FixedClock(NOW + timedelta(days=1))

    result = get_sleep(Repository(session), settings, later)

    assert len(result.days) == 7
    assert result.days[-1].day == "2026-11-26"
    assert result.stale is True


async def test_rest_empty(app: FastAPI) -> None:
    response = await get(app, "/garmin/sleep")

    assert response.status_code == 200
    assert response.json() == {"days": [], "as_of": None, "stale": True}


async def test_rest_returns_days(app: FastAPI, session: Session) -> None:
    seed(session)

    body = (await get(app, "/garmin/sleep?days=2")).json()

    assert body["days"] == [
        {"day": "2026-11-24", "sleep_hours": None},
        {"day": "2026-11-25", "sleep_hours": 7.5},
    ]
    assert body["as_of"] == "2026-11-25T11:00:00Z"
    assert body["stale"] is False
    assert "resting_hr" not in str(body) and "steps" not in str(body)


async def test_rest_rejects_bad_days(app: FastAPI) -> None:
    assert (await get(app, "/garmin/sleep?days=0")).status_code == 422
    assert (await get(app, "/garmin/sleep?days=91")).status_code == 422
