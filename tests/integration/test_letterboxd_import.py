from datetime import UTC, date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from homeserver.sources.base import Record
from homeserver.sources.letterboxd.client import FilmEntry
from homeserver.sources.letterboxd.import_csv import import_csv
from homeserver.sources.letterboxd.keys import watch_key
from homeserver.sources.letterboxd.source import LetterboxdSource
from homeserver.store.repo import Repository

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "letterboxd" / "diary.csv"
TZ = ZoneInfo("Europe/Copenhagen")


def test_reimport_is_idempotent(session: Session) -> None:
    repo = Repository(session)
    first = import_csv(FIXTURE, repo, TZ)
    second = import_csv(FIXTURE, repo, TZ)

    assert (first.imported, first.skipped) == (3, 0)
    assert (second.imported, second.skipped) == (3, 0)
    assert len(repo.list_records("letterboxd", "film_watch")) == 3


async def test_rss_entry_for_same_watch_does_not_duplicate(session: Session) -> None:
    repo = Repository(session)
    import_csv(FIXTURE, repo, TZ)

    async def fetch(_: str) -> list[FilmEntry]:
        return [
            FilmEntry(
                guid="letterboxd-review-1",
                title="Focker In-Law",
                year=2026,
                watched_date=date(2026, 11, 23),
                rating=2.0,
                rewatch=False,
                review_text="ok",
                tmdb_id=1,
                link="https://letterboxd.com/u/film/focker-in-law/",
            )
        ]

    for record in await LetterboxdSource("u", TZ, 360, 1440, fetch).fetch():
        repo.upsert_record(record)
    session.flush()

    rows = repo.list_records("letterboxd", "film_watch")
    assert len(rows) == 3
    focker = next(r for r in rows if r.payload["title"] == "Focker In-Law")
    assert focker.payload["rating"] == 2.0  # RSS data wins


def test_import_replaces_legacy_guid_row_of_same_watch(session: Session) -> None:
    repo = Repository(session)
    at = datetime.combine(date(2026, 11, 23), time(12, 0), tzinfo=TZ).astimezone(UTC)
    repo.upsert_record(
        Record(
            "letterboxd",
            "film_watch",
            "letterboxd-review-1",
            {"title": "Focker In-Law", "year": 2026, "rating": 1.5},
            at,
        )
    )
    session.flush()

    import_csv(FIXTURE, repo, TZ)

    ids = {r.external_id for r in repo.list_records("letterboxd", "film_watch")}
    assert "letterboxd-review-1" not in ids
    assert watch_key("Focker In-Law", 2026, date(2026, 11, 23)) in ids
    assert len(ids) == 3
