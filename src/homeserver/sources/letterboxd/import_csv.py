"""One-off importer for a Letterboxd `diary.csv` (full history; the RSS feed shows only recent).

    python -m homeserver.sources.letterboxd.import_csv <path>

No network. Records use the same external_id as the RSS source (see `keys.watch_key`), so
re-running is idempotent and a later RSS fetch of the same watch updates the row instead of
duplicating it. Required columns: Date, Name, Year, Letterboxd URI, Rating. Optional: Rewatch,
Tags, Watched Date (the watched date falls back to Date). Unparseable rows are skipped and counted.

    python -m homeserver.sources.letterboxd.import_csv --watchlist <path>

Imports `watchlist.csv` (Date, Name, Year, Letterboxd URI) as `film_watchlist` records. The CSV is
the whole list: a re-import replaces the stored set, so films removed on Letterboxd disappear.
"""

import argparse
import csv
import io
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import delete

from homeserver.core.config import get_settings
from homeserver.sources.base import Record
from homeserver.sources.letterboxd.keys import watch_key, watchlist_key
from homeserver.store.db import make_engine, make_open_repo
from homeserver.store.models import RecordRow
from homeserver.store.repo import Repository

REQUIRED_COLUMNS = ("Date", "Name", "Year", "Letterboxd URI", "Rating")
WATCHLIST_COLUMNS = ("Date", "Name", "Year", "Letterboxd URI")


class CsvFormatError(Exception):
    """The file is not a usable diary.csv."""


@dataclass(frozen=True)
class CsvEntry:
    title: str
    year: int | None
    watched_date: date
    rating: float | None
    rewatch: bool
    tags: list[str]
    uri: str


@dataclass
class ParseResult:
    entries: list[CsvEntry] = field(default_factory=list)
    skipped: int = 0


@dataclass(frozen=True)
class ImportResult:
    imported: int
    skipped: int


@dataclass(frozen=True)
class WatchlistEntry:
    title: str
    year: int | None
    added: date
    uri: str


@dataclass
class WatchlistParseResult:
    entries: list[WatchlistEntry] = field(default_factory=list)
    skipped: int = 0


def parse_diary_csv(text: str) -> ParseResult:
    reader = csv.DictReader(io.StringIO(text))
    columns = reader.fieldnames or []
    missing = [c for c in REQUIRED_COLUMNS if c not in columns]
    if missing:
        raise CsvFormatError(f"missing required column(s): {', '.join(missing)}")
    result = ParseResult()
    try:
        for row in reader:
            entry = _parse_row(row)
            if entry is None:
                result.skipped += 1
            else:
                result.entries.append(entry)
    except csv.Error as exc:
        raise CsvFormatError(f"not valid CSV: {exc}") from None
    return result


def _parse_row(row: dict[str, str | None]) -> CsvEntry | None:
    def cell(name: str) -> str:
        return (row.get(name) or "").strip()

    if any(row.get(c) is None for c in REQUIRED_COLUMNS):
        return None  # short row
    try:
        title = cell("Name")
        if not title:
            return None
        watched = date.fromisoformat(cell("Watched Date") or cell("Date"))
        year = int(cell("Year")) if cell("Year") else None
        rating = float(cell("Rating")) if cell("Rating") else None
    except ValueError:
        return None
    if rating is not None and not 0.5 <= rating <= 5.0:
        return None
    return CsvEntry(
        title=title,
        year=year,
        watched_date=watched,
        rating=rating,
        rewatch=cell("Rewatch").lower() == "yes",
        tags=[t.strip() for t in cell("Tags").split(",") if t.strip()],
        uri=cell("Letterboxd URI"),
    )


def parse_watchlist_csv(text: str) -> WatchlistParseResult:
    reader = csv.DictReader(io.StringIO(text))
    columns = reader.fieldnames or []
    missing = [c for c in WATCHLIST_COLUMNS if c not in columns]
    if missing:
        raise CsvFormatError(f"missing required column(s): {', '.join(missing)}")
    result = WatchlistParseResult()
    try:
        for row in reader:
            entry = _parse_watchlist_row(row)
            if entry is None:
                result.skipped += 1
            else:
                result.entries.append(entry)
    except csv.Error as exc:
        raise CsvFormatError(f"not valid CSV: {exc}") from None
    return result


def _parse_watchlist_row(row: dict[str, str | None]) -> WatchlistEntry | None:
    def cell(name: str) -> str:
        return (row.get(name) or "").strip()

    if any(row.get(c) is None for c in WATCHLIST_COLUMNS):
        return None  # short row
    title = cell("Name")
    if not title:
        return None
    try:
        added = date.fromisoformat(cell("Date"))
        year = int(cell("Year")) if cell("Year") else None
    except ValueError:
        return None
    return WatchlistEntry(title=title, year=year, added=added, uri=cell("Letterboxd URI"))


def watchlist_record(entry: WatchlistEntry, tz: ZoneInfo) -> Record:
    return Record(
        source="letterboxd",
        kind="film_watchlist",
        external_id=watchlist_key(entry.title, entry.year),
        payload={"title": entry.title, "year": entry.year, "link": entry.uri},
        observed_at=datetime.combine(entry.added, time(12, 0), tzinfo=tz).astimezone(UTC),
    )


def import_watchlist(path: Path, repo: Repository, tz: ZoneInfo) -> ImportResult:
    """Replace the stored watchlist with the CSV's rows; the caller commits."""
    return import_watchlist_parsed(load_watchlist(path), repo, tz)


def load_watchlist(path: Path) -> WatchlistParseResult:
    return parse_watchlist_csv(path.read_text(encoding="utf-8-sig"))


def import_watchlist_parsed(
    parsed: WatchlistParseResult, repo: Repository, tz: ZoneInfo
) -> ImportResult:
    records = [watchlist_record(e, tz) for e in parsed.entries]
    keys = {r.external_id for r in records}
    repo.session.execute(
        delete(RecordRow).where(
            RecordRow.source == "letterboxd",
            RecordRow.kind == "film_watchlist",
            RecordRow.external_id.not_in(keys),
        )
    )
    for record in records:
        repo.upsert_record(record)
    return ImportResult(imported=len(records), skipped=parsed.skipped)


def to_record(entry: CsvEntry, tz: ZoneInfo) -> Record:
    return Record(
        source="letterboxd",
        kind="film_watch",
        external_id=watch_key(entry.title, entry.year, entry.watched_date),
        payload={
            "title": entry.title,
            "year": entry.year,
            "rating": entry.rating,
            "rewatch": entry.rewatch,
            "tmdb_id": None,
            "link": entry.uri,
            "review_text": None,
        },
        observed_at=datetime.combine(entry.watched_date, time(12, 0), tzinfo=tz).astimezone(UTC),
    )


def import_csv(path: Path, repo: Repository, tz: ZoneInfo) -> ImportResult:
    """Upsert every parseable row; the caller commits."""
    return import_parsed(load_diary(path), repo, tz)


def load_diary(path: Path) -> ParseResult:
    return parse_diary_csv(path.read_text(encoding="utf-8-sig"))


def import_parsed(parsed: ParseResult, repo: Repository, tz: ZoneInfo) -> ImportResult:
    records = [to_record(e, tz) for e in parsed.entries]
    keys = {r.external_id for r in records}
    _drop_legacy_rows(repo, keys, tz)
    for record in records:
        repo.upsert_record(record)
    return ImportResult(imported=len(records), skipped=parsed.skipped)


def _drop_legacy_rows(repo: Repository, keys: set[str], tz: ZoneInfo) -> None:
    """Remove RSS rows stored under the old guid id for a watch the CSV now covers."""
    for old in repo.list_records("letterboxd", "film_watch"):
        if old.external_id.startswith("film:"):
            continue
        title = old.payload.get("title")
        year = old.payload.get("year")
        if not isinstance(title, str):
            continue
        key = watch_key(
            title, year if isinstance(year, int) else None, old.observed_at.astimezone(tz).date()
        )
        if key in keys:
            repo.session.execute(
                delete(RecordRow).where(
                    RecordRow.source == old.source,
                    RecordRow.kind == old.kind,
                    RecordRow.external_id == old.external_id,
                )
            )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import a Letterboxd diary.csv or watchlist.csv")
    parser.add_argument("path", type=Path)
    parser.add_argument(
        "--watchlist", action="store_true", help="the file is watchlist.csv, not diary.csv"
    )
    args = parser.parse_args(argv)
    try:
        # validate the file before touching config or the DB
        parsed: ParseResult | WatchlistParseResult = (
            load_watchlist(args.path) if args.watchlist else load_diary(args.path)
        )
        settings = get_settings()
        tz = ZoneInfo(settings.timezone)
        engine = make_engine(settings.database_url)
        try:
            with make_open_repo(engine)() as repo:
                if isinstance(parsed, WatchlistParseResult):
                    result = import_watchlist_parsed(parsed, repo, tz)
                else:
                    result = import_parsed(parsed, repo, tz)
                repo.session.commit()
        finally:
            engine.dispose()
    except (OSError, UnicodeDecodeError, CsvFormatError) as exc:
        print(f"import failed: {exc}", file=sys.stderr)
        return 1
    print(f"imported {result.imported}, skipped {result.skipped}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
