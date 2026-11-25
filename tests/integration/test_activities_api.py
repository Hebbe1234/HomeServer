from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.activities import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import get_activities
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


def activity(session: Session, ident: int, at: datetime, kind: str, km: int) -> None:
    local = at.strftime("%Y-%m-%d %H:%M:%S")
    Repository(session).upsert_record(
        Record(
            "garmin",
            "activity",
            str(ident),
            {
                "id": ident,
                "name": f"{kind} {ident}",
                "type": kind,
                "start_local": local,
                "distance_m": km * 1000,
                "duration_s": km * 360,
                "calories": 100 * km,
                "avg_hr": None,
            },
            at,
        )
    )


def seed(session: Session) -> None:
    activity(session, 1, NOW - timedelta(days=40), "running", 5)  # outside the default 30 days
    activity(session, 2, NOW - timedelta(days=10), "cycling", 30)
    activity(session, 3, NOW - timedelta(days=2), "running", 8)
    activity(session, 4, NOW - timedelta(days=1), "running", 10)
    Repository(session).mark_success("garmin", NOW - timedelta(hours=1))


def test_query_newest_first_within_days(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)

    result = get_activities(Repository(session), settings, clock)

    assert [a.id for a in result.activities] == [4, 3, 2]
    first = result.activities[0]
    assert (first.type, first.distance_m, first.duration_s, first.calories) == (
        "running",
        10000,
        3600,
        1000,
    )
    assert first.avg_hr is None
    assert first.started_at == NOW - timedelta(days=1)
    assert result.as_of == NOW - timedelta(hours=1)
    assert result.stale is False


def test_query_filters_by_type_days_and_limit(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)
    repo = Repository(session)

    assert [a.id for a in get_activities(repo, settings, clock, type="running").activities] == [
        4,
        3,
    ]
    assert [a.id for a in get_activities(repo, settings, clock, days=3).activities] == [4, 3]
    assert [a.id for a in get_activities(repo, settings, clock, days=365).activities] == [
        4,
        3,
        2,
        1,
    ]
    assert [a.id for a in get_activities(repo, settings, clock, limit=1).activities] == [4]


def test_query_stale_without_recent_success(settings: Settings, session: Session) -> None:
    seed(session)
    later = FixedClock(NOW + timedelta(days=1))

    assert get_activities(Repository(session), settings, later).stale is True


async def test_rest_empty(app: FastAPI) -> None:
    response = await get(app, "/activities")

    assert response.status_code == 200
    assert response.json() == {"activities": [], "as_of": None, "stale": True}


async def test_rest_returns_activities_and_filters(app: FastAPI, session: Session) -> None:
    seed(session)

    body = (await get(app, "/activities")).json()
    assert [a["id"] for a in body["activities"]] == [4, 3, 2]
    assert body["activities"][0] == {
        "id": 4,
        "name": "running 4",
        "type": "running",
        "started_at": "2026-11-24T12:00:00Z",
        "distance_m": 10000,
        "duration_s": 3600,
        "calories": 1000,
        "avg_hr": None,
    }
    assert body["stale"] is False

    only = (await get(app, "/activities?type=cycling&days=60")).json()
    assert [a["id"] for a in only["activities"]] == [2]
    limited = (await get(app, "/activities?limit=2&days=365")).json()
    assert [a["id"] for a in limited["activities"]] == [4, 3]


@pytest.mark.parametrize("query", ["days=0", "days=4000", "limit=0", "limit=1000"])
async def test_rest_rejects_bad_params(app: FastAPI, query: str) -> None:
    assert (await get(app, f"/activities?{query}")).status_code == 422


async def get(app: FastAPI, path: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(path)
