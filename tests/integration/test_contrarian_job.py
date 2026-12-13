from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

from homeserver.contrarian import Candidate, Cell, HistoryFilm
from homeserver.contrarian_job import Ports, run_contrarian
from homeserver.core.config import Settings
from homeserver.sources.base import Record
from homeserver.sources.streaming.client import Provider
from homeserver.store.models import ContrarianPickRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 13, 8, 0, tzinfo=UTC)
MY_SERVICE = 8  # Netflix id in settings below


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        streaming_my_services=str(MY_SERVICE),
    )


def cand(tmdb_id: int, year: int = 1975, rating: float = 8.0) -> Candidate:
    return Candidate(tmdb_id, f"Film {tmdb_id}", year, (18,), "fr", rating, 900, "/p.jpg")


def watched(session: Session, tmdb_id: int, year: int = 2015) -> None:
    Repository(session).upsert_record(
        Record(
            "letterboxd",
            "film_watch",
            f"w{tmdb_id}",
            {"title": f"W{tmdb_id}", "year": year, "tmdb_id": tmdb_id},
            NOW,
        )
    )


def jellyfin(session: Session, tmdb_id: int) -> None:
    Repository(session).upsert_record(
        Record(
            "jellyfin",
            "film",
            f"jellyfin:{tmdb_id}",
            {"title": "J", "year": 1962, "tmdb_id": tmdb_id, "played": False},
            NOW,
        )
    )


class Fake:
    def __init__(
        self, candidates: list[Candidate], providers: dict[int, list[Provider]] | None = None
    ) -> None:
        self.candidates = candidates
        self.providers = providers or {}
        self.discover_calls: list[Cell] = []
        self.provider_calls: list[int] = []

    def ports(self) -> Ports:
        async def discover(cell: Cell) -> list[Candidate]:
            self.discover_calls.append(cell)
            return self.candidates

        async def meta(tmdb_id: int) -> HistoryFilm | None:
            return HistoryFilm(2015, (28,), "en")

        async def providers(tmdb_id: int) -> list[Provider]:
            self.provider_calls.append(tmdb_id)
            return self.providers.get(tmdb_id, [])

        return Ports(discover=discover, history_meta=meta, providers=providers)


async def run(session: Session, settings: Settings, fake: Fake, now: datetime = NOW) -> None:
    await run_contrarian(Repository(session), settings, FixedClock(now), fake.ports())


async def test_picks_a_title_in_the_jellyfin_library(session: Session, settings: Settings) -> None:
    watched(session, 1)
    jellyfin(session, 10)
    await run(session, settings, Fake([cand(10), cand(11)]))
    row = Repository(session).contrarian_for_month("2026-12")
    assert row is not None and row.tmdb_id == 10
    assert row.available_on == "jellyfin" and row.reason and row.poster_path == "/p.jpg"
    assert row.verdict is None


async def test_streaming_availability_counts_only_my_services(
    session: Session, settings: Settings
) -> None:
    fake = Fake(
        [cand(10, rating=9.0), cand(11, rating=8.0)],
        {10: [Provider(337, "Disney Plus")], 11: [Provider(MY_SERVICE, "Netflix")]},
    )
    await run(session, settings, fake)
    row = Repository(session).contrarian_for_month("2026-12")
    assert row is not None and row.tmdb_id == 11 and row.available_on == "streaming"


async def test_unavailable_titles_are_never_picked(session: Session, settings: Settings) -> None:
    await run(session, settings, Fake([cand(10), cand(11)]))
    row = Repository(session).contrarian_for_month("2026-12")
    assert row is not None and row.tmdb_id is None
    assert row.available_on == "none" and row.skip_reason == "nothing_available"


async def test_job_twice_in_a_month_leaves_one_row(session: Session, settings: Settings) -> None:
    jellyfin(session, 10)
    fake = Fake([cand(10)])
    await run(session, settings, fake)
    calls = len(fake.discover_calls)
    await run(session, settings, fake, NOW.replace(day=20))
    assert len(fake.discover_calls) == calls
    assert len(Repository(session).contrarian_recent()) == 1


async def test_logged_films_are_excluded(session: Session, settings: Settings) -> None:
    watched(session, 10)
    jellyfin(session, 10)
    jellyfin(session, 11)
    await run(session, settings, Fake([cand(10, rating=9.0), cand(11)]))
    row = Repository(session).contrarian_for_month("2026-12")
    assert row is not None and row.tmdb_id == 11


def add_pick(session: Session, month: str, verdict: str | None, tmdb: int | None = 1) -> None:
    Repository(session).add_contrarian(
        ContrarianPickRow(
            month=month,
            tmdb_id=tmdb,
            title="T" if tmdb else None,
            available_on="jellyfin" if tmdb else "none",
            skip_reason=None if tmdb else "backoff",
            created_at=NOW,
            verdict=verdict,
        )
    )


async def test_three_not_for_me_in_a_row_skips_one_month_then_resumes(
    session: Session, settings: Settings
) -> None:
    for m in ("2026-09", "2026-10", "2026-11"):
        add_pick(session, m, "not_for_me")
    jellyfin(session, 10)
    fake = Fake([cand(10)])
    await run(session, settings, fake)
    row = Repository(session).contrarian_for_month("2026-12")
    assert row is not None and row.tmdb_id is None and row.skip_reason == "backoff"
    assert fake.discover_calls == []
    await run(session, settings, fake, datetime(2027, 1, 3, tzinfo=UTC))
    jan = Repository(session).contrarian_for_month("2027-01")
    assert jan is not None and jan.tmdb_id == 10


async def test_two_not_for_me_then_loved_does_not_skip(
    session: Session, settings: Settings
) -> None:
    add_pick(session, "2026-09", "not_for_me")
    add_pick(session, "2026-10", "not_for_me")
    add_pick(session, "2026-11", "loved")
    jellyfin(session, 10)
    await run(session, settings, Fake([cand(10)]))
    row = Repository(session).contrarian_for_month("2026-12")
    assert row is not None and row.tmdb_id == 10


async def test_backoff_counts_only_picks_after_the_skip(
    session: Session, settings: Settings
) -> None:
    for m in ("2026-06", "2026-07", "2026-08"):
        add_pick(session, m, "not_for_me")
    add_pick(session, "2026-09", None, tmdb=None)  # the skip
    add_pick(session, "2026-10", "not_for_me")
    jellyfin(session, 10)
    await run(session, settings, Fake([cand(10)]))
    row = Repository(session).contrarian_for_month("2026-12")
    assert row is not None and row.tmdb_id == 10
