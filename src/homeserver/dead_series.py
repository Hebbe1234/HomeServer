"""Dead series: recurring calendar series that are dying quietly.

Pure. The gcal source stores one `series_instance` record per past instance of a recurring
series (confirmed, cancelled or moved). A series is dying when at least 3 of its last 5
instances were cancelled or moved, or when its last held instance is 5+ weeks old although
later instances kept appearing. Series with fewer than 5 past instances are ignored, silenced
series are skipped, and at most two candidates come back, worst first.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from homeserver.sources.base import Record

WINDOW = 5  # the last N expected instances are judged
BAD_THRESHOLD = 3  # this many cancelled or moved among them
STALE_DAYS = 35  # last held instance this old (5 weeks) while later ones kept appearing
MAX_CANDIDATES = 2
SILENCE_DAYS = 90  # a quarter: how long an answered series is left alone
ANSWERS = ("keep", "fortnightly", "end")
FALLBACK_NAME = "Recurring event"


@dataclass(frozen=True)
class SeriesInstance:
    series_id: str
    original_start: datetime
    status: str  # "confirmed", "cancelled" or "moved"


@dataclass(frozen=True)
class DeadSeries:
    series_id: str
    name: str
    bad: int  # cancelled or moved among the judged instances
    window: int  # how many instances were judged
    last_held: datetime | None
    evidence: str


def _parse_when(value: str) -> datetime:
    if "T" in value:
        parsed = datetime.fromisoformat(value)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return datetime.combine(date.fromisoformat(value), time(0), tzinfo=UTC)


def instances_from_records(records: Iterable[Record]) -> list[SeriesInstance]:
    """`series_instance` records as instances; malformed payloads are skipped."""
    out: list[SeriesInstance] = []
    for record in records:
        payload: dict[str, Any] = record.payload
        series_id = payload.get("series_id")
        original = payload.get("original_start")
        status = payload.get("status")
        if not (
            isinstance(series_id, str)
            and isinstance(original, str)
            and isinstance(status, str)
            and series_id
        ):
            continue
        try:
            out.append(SeriesInstance(series_id, _parse_when(original), status))
        except ValueError:
            continue
    return sorted(out, key=lambda i: (i.original_start, i.series_id))


def _weeks_ago(then: datetime, now: datetime) -> str:
    weeks = max(0, (now - then).days // 7)
    if weeks == 0:
        return "this week"
    return "1 week ago" if weeks == 1 else f"{weeks} weeks ago"


def _evidence(
    name: str, bad: int, cancelled: int, last_held: datetime | None, now: datetime
) -> str:
    if cancelled == bad:
        what = "cancelled"
    elif cancelled == 0:
        what = "moved"
    else:
        what = "cancelled or moved"
    held = (
        "none held in the window"
        if last_held is None
        else f"last held {_weeks_ago(last_held, now)}"
    )
    return f"{name}: {bad} of the last {WINDOW} {what}, {held}"


def find_dead_series(
    instances: Iterable[SeriesInstance],
    names: Mapping[str, str],
    silenced_until: Mapping[str, datetime],
    now: datetime,
) -> list[DeadSeries]:
    """Up to two dying series, worst first. Instances after `now` are not yet expected."""
    by_series: dict[str, list[SeriesInstance]] = {}
    for inst in instances:
        if inst.original_start <= now:
            by_series.setdefault(inst.series_id, []).append(inst)
    found: list[tuple[int, float, DeadSeries]] = []
    for series_id, items in by_series.items():
        until = silenced_until.get(series_id)
        if until is not None and until > now:
            continue
        if len(items) < WINDOW:
            continue
        items.sort(key=lambda i: i.original_start)
        last = items[-WINDOW:]
        cancelled = sum(1 for i in last if i.status == "cancelled")
        bad = cancelled + sum(1 for i in last if i.status == "moved")
        held = [i for i in items if i.status == "confirmed"]
        last_held = held[-1].original_start if held else None
        later_exist = last_held is None or items[-1].original_start > last_held
        stale = later_exist and (last_held is None or now - last_held >= timedelta(days=STALE_DAYS))
        if bad < BAD_THRESHOLD and not stale:
            continue
        name = names.get(series_id) or FALLBACK_NAME
        age = float("inf") if last_held is None else (now - last_held).total_seconds()
        found.append(
            (
                bad,
                age,
                DeadSeries(
                    series_id,
                    name,
                    bad,
                    WINDOW,
                    last_held,
                    _evidence(name, bad, cancelled, last_held, now),
                ),
            )
        )
    found.sort(key=lambda t: (-t[0], -t[1], t[2].series_id))
    return [t[2] for t in found[:MAX_CANDIDATES]]
