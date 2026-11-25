"""Parse The StoryGraph library export CSV into book Records."""

import csv
import hashlib
import io
from datetime import UTC, date, datetime, time
from typing import Any

from homeserver.sources.base import Record

SOURCE = "storygraph"
KIND = "book"
DATE_FORMAT = "%Y/%m/%d"


def _text(row: dict[str, str], column: str) -> str | None:
    value = (row.get(column) or "").strip()
    return value or None


def _date(value: str | None) -> date | None:
    if value is None:
        return None
    try:
        return datetime.strptime(value, DATE_FORMAT).date()
    except ValueError:
        return None


def _rating(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        rating = float(value)
    except ValueError:
        return None
    return rating if 0 < rating <= 5 else None


def _count(value: str | None) -> int:
    return int(value) if value is not None and value.isdigit() else 0


def _split(value: str | None) -> list[str]:
    return [part.strip() for part in (value or "").split(",") if part.strip()]


def _external_id(isbn: str | None, title: str, authors: list[str]) -> str:
    if isbn:
        return isbn
    digest = hashlib.sha256("\x1f".join([title.casefold(), *authors]).encode()).hexdigest()
    return f"sha256:{digest[:16]}"


def parse_csv(text: str) -> list[Record]:
    """Rows without a title or a usable date are skipped. observed_at is the last date read,
    else the date added (noon UTC)."""
    records: list[Record] = []
    for row in csv.DictReader(io.StringIO(text)):
        title = _text(row, "Title")
        last_read = _date(_text(row, "Last Date Read"))
        added = _date(_text(row, "Date Added"))
        observed = last_read or added
        if title is None or observed is None:
            continue
        authors = _split(_text(row, "Authors"))
        isbn = _text(row, "ISBN/UID")
        payload: dict[str, Any] = {
            "title": title,
            "authors": authors,
            "isbn": isbn,
            "format": _text(row, "Format"),
            "read_status": _text(row, "Read Status"),
            "rating": _rating(_text(row, "Star Rating")),
            "date_added": added.isoformat() if added else None,
            "last_date_read": last_read.isoformat() if last_read else None,
            "dates_read": _text(row, "Dates Read"),
            "read_count": _count(_text(row, "Read Count")),
            "review": _text(row, "Review"),
            "tags": _split(_text(row, "Tags")),
        }
        records.append(
            Record(
                source=SOURCE,
                kind=KIND,
                external_id=_external_id(isbn, title, authors),
                payload=payload,
                observed_at=datetime.combine(observed, time(12, 0), tzinfo=UTC),
            )
        )
    return records
