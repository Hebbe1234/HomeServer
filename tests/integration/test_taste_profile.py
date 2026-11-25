from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.queries import get_taste_profile
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

TZ = ZoneInfo("Europe/Copenhagen")
NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


def film(
    session: Session, guid: str, title: str, watched: date, rating: float | None, year: int = 2020
) -> None:
    at = datetime.combine(watched, time(12, 0), tzinfo=TZ).astimezone(UTC)
    Repository(session).upsert_record(
        Record(
            "letterboxd", "film_watch", guid, {"title": title, "year": year, "rating": rating}, at
        )
    )


def library(
    session: Session, loans: list[dict[str, object]], reservations: list[dict[str, object]]
) -> None:
    Repository(session).upsert_record(
        Record(
            "library",
            "library_snapshot",
            "snapshot",
            {"loans": loans, "reservations": reservations},
            NOW - timedelta(hours=1),
        )
    )


def test_film_buckets_at_boundaries(
    session: Session, settings: Settings, clock: FixedClock
) -> None:
    film(session, "a", "Four", date(2026, 11, 1), 4.0)
    film(session, "b", "ThreePointFive", date(2026, 11, 2), 3.5)
    film(session, "c", "Two", date(2026, 11, 3), 2.0)
    film(session, "d", "TwoPointFive", date(2026, 11, 4), 2.5)
    film(session, "e", "Unrated", date(2026, 11, 5), None)
    session.flush()

    p = get_taste_profile(Repository(session), settings, clock, "film")

    assert [f.title for f in p.favourites] == ["Four"]
    assert [f.title for f in p.disliked] == ["Two"]
    assert {f.title for f in p.watched} == {
        "Four",
        "ThreePointFive",
        "Two",
        "TwoPointFive",
        "Unrated",
    }
    assert p.count == 5
    assert p.rating_distribution == {"2.0": 1, "2.5": 1, "3.5": 1, "4.0": 1}
    assert p.watched[0].year == 2020


def test_film_caps_and_order(session: Session, settings: Settings, clock: FixedClock) -> None:
    for i in range(40):
        film(session, f"f{i}", f"Fav{i}", date(2026, 1, 1) + timedelta(days=i), 5.0)
    for i in range(20):
        film(session, f"d{i}", f"Dis{i}", date(2025, 1, 1) + timedelta(days=i), 1.0)
    session.flush()

    p = get_taste_profile(Repository(session), settings, clock, "film")

    assert len(p.favourites) == 30
    assert p.favourites[0].title == "Fav39"
    assert len(p.disliked) == 15
    assert len(p.recent) == 15
    assert p.recent[0].title == "Fav39"
    assert len(p.watched) == 60


def test_rewatch_listed_once(session: Session, settings: Settings, clock: FixedClock) -> None:
    film(session, "a", "Same", date(2026, 1, 1), 5.0)
    film(session, "b", "Same", date(2026, 2, 1), 5.0)
    session.flush()

    p = get_taste_profile(Repository(session), settings, clock, "film")

    assert len(p.watched) == 1
    assert len(p.favourites) == 1
    assert p.count == 2


def test_film_without_data(session: Session, settings: Settings, clock: FixedClock) -> None:
    p = get_taste_profile(Repository(session), settings, clock, "film")

    assert p.watched == [] and p.favourites == [] and p.disliked == [] and p.recent == []
    assert p.rating_distribution == {}
    assert p.count == 0
    assert p.stale is True


def test_film_fresh_status(session: Session, settings: Settings, clock: FixedClock) -> None:
    film(session, "a", "A", date(2026, 11, 1), 3.0)
    Repository(session).mark_success("letterboxd", NOW - timedelta(hours=1))
    session.flush()

    p = get_taste_profile(Repository(session), settings, clock, "film")

    assert p.stale is False
    assert p.as_of == NOW - timedelta(hours=1)


def test_book_from_library(session: Session, settings: Settings, clock: FixedClock) -> None:
    library(
        session,
        [{"id": "1", "title": "Dune", "due": "2026-12-01", "author": "Frank Herbert"}],
        [{"id": "2", "title": "Emma", "state": "ready", "pickup_by": None}],
    )
    session.flush()

    p = get_taste_profile(Repository(session), settings, clock, "book")

    assert [(b.title, b.author) for b in p.loans] == [("Dune", "Frank Herbert")]
    assert [b.title for b in p.reservations] == ["Emma"]
    assert p.stale is False


def test_book_without_data(session: Session, settings: Settings, clock: FixedClock) -> None:
    p = get_taste_profile(Repository(session), settings, clock, "book")

    assert p.loans == [] and p.reservations == []
    assert p.stale is True


def test_unknown_kind(session: Session, settings: Settings, clock: FixedClock) -> None:
    with pytest.raises(ValueError, match="kind"):
        get_taste_profile(Repository(session), settings, clock, "game")  # type: ignore[arg-type]
