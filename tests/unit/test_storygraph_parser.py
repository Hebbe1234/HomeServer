from datetime import UTC, datetime
from pathlib import Path

from homeserver.sources.storygraph.parser import parse_csv

FIXTURE = Path(__file__).parent.parent / "fixtures" / "storygraph" / "export.csv"


def records():
    return {r.payload["title"]: r for r in parse_csv(FIXTURE.read_text(encoding="utf-8"))}


def test_skips_rows_without_usable_date():
    assert set(records()) == {"The Test Book", "Currently Open", "Wanted Thing"}


def test_read_book_fields():
    r = records()["The Test Book"]
    assert (r.source, r.kind, r.external_id) == ("storygraph", "book", "9780000000001")
    assert r.observed_at == datetime(2026, 2, 10, 12, tzinfo=UTC)
    p = r.payload
    assert p["authors"] == ["Ann Author", "Bo Writer"]
    assert p["read_status"] == "read"
    assert p["rating"] == 4.25
    assert p["review"] == 'Fun, and "quoted".'
    assert p["tags"] == ["fiction", "favorites"]
    assert p["read_count"] == 1
    assert p["last_date_read"] == "2026-02-10"


def test_unread_falls_back_to_date_added_and_has_no_rating():
    r = records()["Currently Open"]
    assert r.observed_at == datetime(2026, 3, 1, 12, tzinfo=UTC)
    assert r.payload["rating"] is None
    assert r.payload["last_date_read"] is None


def test_missing_isbn_gets_stable_hash_id():
    a = records()["Wanted Thing"].external_id
    assert a.startswith("sha256:")
    assert a == records()["Wanted Thing"].external_id
