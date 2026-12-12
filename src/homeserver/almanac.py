"""Admin almanac: recurring Danish administrative dates from a curated YAML file.

Each entry has a date rule (fixed month/day, or the nth weekday of a month), optional per-year
override dates (a moved deadline replaces the rule for that year only), a source URL and the day
it was last verified. The functions here are pure; loading the file is the only I/O.
"""

import calendar
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import yaml

# In a source checkout the file sits beside src/; in the Docker image it is copied to /app/data
# and the project is installed into site-packages, so fall back to the working directory.
_REPO_FILE = Path(__file__).resolve().parents[2] / "data" / "almanac.yaml"
DEFAULT_PATH = _REPO_FILE if _REPO_FILE.is_file() else Path("data/almanac.yaml")

_ENTRY_KEYS = {"id", "title", "url", "verified_on", "rule", "overrides", "approx"}
_SEARCH_YEARS = 30  # enough for a "fifth Monday of February", which is rare


class AlmanacError(ValueError):
    """The almanac file is malformed."""


@dataclass(frozen=True)
class Entry:
    id: str
    title: str
    url: str
    verified_on: date
    rule: Mapping[str, int]  # {month, day} or {month, nth, weekday}
    overrides: Mapping[int, date]
    approx: bool


def _rule_date(rule: Mapping[str, int], year: int) -> date:
    month = rule["month"]
    first_wd, days = calendar.monthrange(year, month)
    if "day" in rule:
        # 29 Feb in a common year falls on 28 Feb.
        return date(year, month, min(rule["day"], days))
    nth, weekday = rule["nth"], rule["weekday"]
    if nth > 0:
        day = 1 + (weekday - first_wd) % 7 + 7 * (nth - 1)
    else:
        last_wd = (first_wd + days - 1) % 7
        day = days - (last_wd - weekday) % 7
    return date(year, month, day)


def occurrence_in_year(entry: Entry, year: int) -> date | None:
    """The entry's date in `year`: the override if any, else the rule (None if no such day)."""
    if year in entry.overrides:
        return entry.overrides[year]
    try:
        return _rule_date(entry.rule, year)
    except ValueError:  # e.g. a fifth Monday that month does not have
        return None


def next_occurrence(entry: Entry, today: date) -> date:
    """The first date on or after `today`."""
    for year in range(today.year, today.year + _SEARCH_YEARS):
        found = occurrence_in_year(entry, year)
        if found is not None and found >= today:
            return found
    raise AlmanacError(f"almanac: entry {entry.id!r} never occurs")


def due_entries(
    entries: Iterable[Entry], today: date, horizon_days: int
) -> list[tuple[Entry, date]]:
    """Entries occurring within `horizon_days` of `today`, soonest first."""
    end = today + timedelta(days=horizon_days)
    due = [(e, next_occurrence(e, today)) for e in entries]
    return sorted(((e, d) for e, d in due if d <= end), key=lambda p: (p[1], p[0].id))


@dataclass(frozen=True)
class Dismissal:
    """The owner's answer for one entry in one year: dismissed, or snoozed until a date."""

    entry_key: str
    year: int
    dismissed: bool
    snoozed_until: date | None


@dataclass(frozen=True)
class AlmanacStatus:
    """Latest state of one entry: next date, last verification, and the task made for it."""

    entry_key: str
    next_date: date
    verified_on: date
    task_id: str | None
    task_for: date | None


def is_hidden(d: Dismissal | None, today: date) -> bool:
    """Dismissed hides for the whole year; a snooze hides until (not on) its date."""
    if d is None:
        return False
    return d.dismissed or (d.snoozed_until is not None and today < d.snoozed_until)


def visible_entries(
    entries: Iterable[Entry],
    today: date,
    horizon_days: int,
    dismissals: Iterable[Dismissal],
) -> list[tuple[Entry, date]]:
    """Like due_entries, but an occurrence the owner dismissed or snoozed is skipped, so a
    dismissed entry returns with next year's date (once that is within the horizon)."""
    by_key = {(d.entry_key, d.year): d for d in dismissals}
    end = today + timedelta(days=horizon_days)
    out: list[tuple[Entry, date]] = []
    for entry in entries:
        for year in range(today.year, today.year + _SEARCH_YEARS):
            found = occurrence_in_year(entry, year)
            if found is None or found < today:
                continue
            if found > end:
                break
            if not is_hidden(by_key.get((entry.id, found.year)), today):
                out.append((entry, found))
                break
    return sorted(out, key=lambda p: (p[1], p[0].id))


REVIEW_DAYS = 30


def review_lines(
    entries: Iterable[Entry],
    today: date,
    dismissals: Iterable[Dismissal],
    horizon_days: int = REVIEW_DAYS,
) -> list[str]:
    """Weekly-review rows for the dates due within `horizon_days`, soonest first, leaving out
    what the owner dismissed or snoozed: '31 Dec (in 20 days): title'."""
    lines: list[str] = []
    for entry, found in visible_entries(entries, today, horizon_days, dismissals):
        n = (found - today).days
        when = "today" if n == 0 else f"in {n} day" + ("" if n == 1 else "s")
        if entry.approx:
            when += ", approx"
        lines.append(f"{found.day} {found:%b} ({when}): {entry.title}")
    return lines


def _int(value: object, what: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise AlmanacError(f"almanac: {what} must be a whole number {low}..{high}")
    return value


def _date(value: object, what: str) -> date:
    if not isinstance(value, date):
        raise AlmanacError(f"almanac: {what} must be a date like 2026-12-31")
    return value


def _parse_rule(raw: object, ident: str) -> dict[str, int]:
    if not isinstance(raw, dict):
        raise AlmanacError(f"almanac: {ident} rule must be a mapping")
    keys = set(raw)
    month = _int(raw.get("month"), f"{ident} rule month", 1, 12)
    if keys == {"month", "day"}:
        day = _int(raw["day"], f"{ident} rule day", 1, 31)
        if day > calendar.monthrange(2000, month)[1]:  # 2000 is a leap year
            raise AlmanacError(f"almanac: {ident} rule day does not exist in that month")
        return {"month": month, "day": day}
    if keys == {"month", "nth", "weekday"}:
        nth = _int(raw["nth"], f"{ident} rule nth", -1, 5)
        if nth == 0:
            raise AlmanacError(f"almanac: {ident} rule nth must be 1..5 or -1")
        weekday = _int(raw["weekday"], f"{ident} rule weekday", 0, 6)
        return {"month": month, "nth": nth, "weekday": weekday}
    raise AlmanacError(f"almanac: {ident} rule needs month plus day, or month, nth and weekday")


def _parse_entry(raw: object) -> Entry:
    if not isinstance(raw, dict):
        raise AlmanacError("almanac: each entry must be a mapping")
    ident = str(raw.get("id", "?"))
    missing = sorted({"id", "title", "url", "verified_on", "rule"} - set(raw))
    unknown = sorted(map(str, set(raw) - _ENTRY_KEYS))
    if missing or unknown:
        raise AlmanacError(f"almanac: entry {ident!r} missing {missing}, unknown {unknown}")
    for key in ("id", "title", "url"):
        if not isinstance(raw[key], str) or not raw[key].strip():
            raise AlmanacError(f"almanac: entry {ident!r} {key} must be text")
    approx = raw.get("approx", False)
    if not isinstance(approx, bool):
        raise AlmanacError(f"almanac: entry {ident!r} approx must be true or false")
    raw_over = raw.get("overrides") or {}
    if not isinstance(raw_over, dict):
        raise AlmanacError(f"almanac: entry {ident!r} overrides must be a year-to-date mapping")
    overrides: dict[int, date] = {}
    for year, day in raw_over.items():
        y = _int(year, f"{ident} override year", 1900, 2200)
        d = _date(day, f"{ident} override for {y}")
        if d.year != y:
            raise AlmanacError(f"almanac: {ident} override for {y} must be a date in {y}")
        overrides[y] = d
    return Entry(
        id=raw["id"],
        title=raw["title"],
        url=raw["url"],
        verified_on=_date(raw["verified_on"], f"{ident} verified_on"),
        rule=_parse_rule(raw["rule"], ident),
        overrides=overrides,
        approx=approx,
    )


def parse_almanac(text: str) -> list[Entry]:
    """Parse the YAML text; anything malformed raises AlmanacError."""
    try:
        data: Any = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise AlmanacError(f"almanac: not valid YAML ({type(exc).__name__})") from None
    if (
        not isinstance(data, dict)
        or set(data) != {"entries"}
        or not isinstance(data["entries"], list)
    ):
        raise AlmanacError("almanac: the top level must be a single 'entries:' list")
    entries = [_parse_entry(r) for r in data["entries"]]
    ids = [e.id for e in entries]
    if len(set(ids)) != len(ids):
        raise AlmanacError("almanac: entry ids must be unique")
    return entries


def load_almanac(path: Path | str = DEFAULT_PATH) -> list[Entry]:
    return parse_almanac(Path(path).read_text(encoding="utf-8"))
