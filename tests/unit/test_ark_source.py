from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx

from homeserver.ark import ARK_OLD_ZIM_DAYS, old_zim_notes
from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.ark.client import ArkFetchError, fetch_books, parse_catalog
from homeserver.sources.ark.source import ArkSource
from homeserver.sources.base import Record

XML = (Path(__file__).parent.parent / "fixtures" / "ark" / "catalog.xml").read_text()
BASE = "http://kiwix:8080"
CATALOG = f"{BASE}/catalog/v2/entries"


def test_parser_reads_name_size_articles_and_zim_date() -> None:
    books = parse_catalog(XML)
    assert [b.name for b in books] == ["wikipedia_da_all_maxi", "wiktionary_da_all_maxi"]
    wiki, wikt = books
    assert wiki.size_bytes == 3221225472 and wiki.article_count == 312000
    assert wiki.zim_date == date(2025, 1, 5)
    assert wikt.size_bytes == 450000000 and wikt.zim_date == date(2026, 10, 20)


def test_parser_rejects_garbage() -> None:
    with pytest.raises(ArkFetchError):
        parse_catalog("<html>not a feed")
    assert parse_catalog('<feed xmlns="http://www.w3.org/2005/Atom"/>') == []


async def test_fetch_books_http_errors_raise() -> None:
    async with httpx.AsyncClient() as client:
        with respx.mock() as router:
            router.get(CATALOG).respond(500)
            with pytest.raises(ArkFetchError):
                await fetch_books(client, BASE)
        with respx.mock() as router:
            router.get(CATALOG).mock(side_effect=httpx.ConnectError("down"))
            with pytest.raises(ArkFetchError):
                await fetch_books(client, BASE)


async def test_source_stores_one_record_per_book_without_content() -> None:
    source = ArkSource(BASE, 1440, 2880)
    assert (source.name, source.interval_minutes, source.max_age_minutes) == ("ark", 1440, 2880)
    with respx.mock() as router:
        router.get(CATALOG).respond(text=XML)
        first = await source.fetch()
        second = await source.fetch()
    assert first == second  # idempotent: same ids and observed_at
    assert [r.external_id for r in first] == [
        "ark:wikipedia_da_all_maxi",
        "ark:wiktionary_da_all_maxi",
    ]
    rec = first[0]
    assert (rec.source, rec.kind) == ("ark", "book")
    assert rec.payload == {
        "name": "wikipedia_da_all_maxi",
        "size_bytes": 3221225472,
        "article_count": 312000,
        "zim_date": "2025-01-05",
    }
    assert rec.observed_at == datetime(2025, 1, 5, tzinfo=UTC)


async def test_source_failure_raises() -> None:
    with respx.mock() as router:
        router.get(CATALOG).respond(503)
        with pytest.raises(ArkFetchError):
            await ArkSource(BASE, 1440, 2880).fetch()


def _book(name: str, zim_date: date) -> Record:
    return Record(
        "ark",
        "book",
        f"ark:{name}",
        {"name": name, "size_bytes": 1, "article_count": 1, "zim_date": zim_date.isoformat()},
        datetime.combine(zim_date, datetime.min.time(), tzinfo=UTC),
    )


def test_old_zim_note_only_for_books_older_than_90_days() -> None:
    today = date(2026, 12, 9)
    fresh = _book("fresh", today - timedelta(days=ARK_OLD_ZIM_DAYS))
    old = _book("old", today - timedelta(days=ARK_OLD_ZIM_DAYS + 1))
    assert old_zim_notes([fresh, old], today) == ["zim older than 90 days: old (2026-09-09)"]
    assert old_zim_notes([fresh], today) == []
    assert old_zim_notes([], today) == []


def test_registry_has_ark_only_when_url_is_set() -> None:
    base = {"database_url": "postgresql://x/y", "home_lat": 55.0, "home_lon": 12.0}
    assert "ark" not in [s.name for s in default_registry(Settings(**base)).all()]
    on = default_registry(Settings(**base, ark_url=BASE))
    (ark,) = [s for s in on.all() if s.name == "ark"]
    assert ark.interval_minutes >= 1440
