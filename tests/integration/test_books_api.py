from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.books import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import get_books
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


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


def book(
    session: Session,
    ext: str,
    title: str,
    status: str,
    observed: date,
    rating: float | None = None,
    last_read: date | None = None,
) -> None:
    Repository(session).upsert_record(
        Record(
            "storygraph",
            "book",
            ext,
            {
                "title": title,
                "authors": ["Ann Author"],
                "isbn": ext,
                "format": None,
                "read_status": status,
                "rating": rating,
                "date_added": observed.isoformat(),
                "last_date_read": last_read.isoformat() if last_read else None,
                "dates_read": None,
                "read_count": 1 if last_read else 0,
                "review": None,
                "tags": [],
            },
            datetime.combine(observed, time(12, 0), tzinfo=UTC),
        )
    )


def seed(session: Session) -> None:
    book(session, "1", "Reading Now", "currently-reading", date(2026, 11, 1))
    book(session, "2", "Newer", "read", date(2026, 11, 20), 4.0, date(2026, 11, 20))
    book(session, "3", "Older", "read", date(2026, 10, 10), 3.0, date(2026, 10, 10))
    book(session, "4", "Ancient", "read", date(2025, 1, 10), 5.0, date(2025, 1, 10))
    book(session, "5", "Unrated", "read", date(2026, 11, 5), None, date(2026, 11, 5))
    book(session, "6", "Wishlist", "to-read", date(2026, 11, 2))
    Repository(session).mark_success("storygraph", NOW - timedelta(hours=1))
    session.flush()


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


def test_query_none_when_no_data(settings: Settings, session: Session, clock: FixedClock) -> None:
    assert get_books(Repository(session), settings, clock, 90) is None


def test_query_splits_and_averages(settings: Settings, session: Session, clock: FixedClock) -> None:
    seed(session)

    result = get_books(Repository(session), settings, clock, 90)

    assert result is not None
    assert [b.title for b in result.currently_reading] == ["Reading Now"]
    assert [b.title for b in result.recently_finished] == ["Newer", "Unrated", "Older"]
    assert result.recently_finished[0].finished == date(2026, 11, 20)
    assert result.recently_finished[0].authors == ["Ann Author"]
    assert result.average_rating == 3.5
    assert result.as_of == NOW - timedelta(hours=1)


def test_query_window(settings: Settings, session: Session, clock: FixedClock) -> None:
    seed(session)

    result = get_books(Repository(session), settings, clock, 10)

    assert result is not None
    assert [b.title for b in result.recently_finished] == ["Newer"]
    assert result.average_rating == 4.0


async def test_endpoint(app: FastAPI, session: Session) -> None:
    seed(session)

    response = await get(app, "/books?days=90")

    assert response.status_code == 200
    body = response.json()
    assert body["currently_reading"][0]["title"] == "Reading Now"
    assert body["recently_finished"][0]["rating"] == 4.0
    assert body["average_rating"] == 3.5


async def test_endpoint_404_without_data(app: FastAPI) -> None:
    assert (await get(app, "/books")).status_code == 404
