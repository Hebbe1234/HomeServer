"""Gap reads: offer one saved article for each short free gap in the day.

`gap_reads` is pure (no I/O): for every gap of 10-25 minutes it picks the candidate with the
longest reading time that still fits, ties going to the oldest saved, then the lowest id. Each
article is used once, at most `MAX_PER_DAY` gaps a day get an offer, nothing is offered from the
evening block on, and skipped articles are never offered. The result depends only on the arguments
(not on input order), so the same day always gives the same offers.

`get_gap_reads` is the glue: free gaps from the pencil code, candidates from unread Instapaper
bookmarks that have a local text copy, reading time from the words of that copy.
"""

import math
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.pencil import PencilSettings, free_gaps
from homeserver.pencilled import busy_intervals
from homeserver.store.repo import Repository

MIN_GAP = 10  # minutes
MAX_GAP = 25  # minutes
MAX_PER_DAY = 2
EVENING_START = time(17)  # gaps never reach into the evening block
WORDS_PER_MINUTE = 200
GAP_READS_DAYS = 14

Interval = tuple[datetime, datetime]


@dataclass(frozen=True)
class Candidate:
    id: str
    minutes: int  # reading time; 0 or less means unknown and the article is not offered
    saved_at: datetime


@dataclass(frozen=True)
class GapRead:
    id: str
    minutes: int
    start: datetime
    end: datetime


def gap_reads(
    gaps: Iterable[Interval],
    candidates: Iterable[Candidate],
    skipped: Collection[str],
    now: datetime,
) -> list[GapRead]:
    """One article per qualifying gap, sorted by gap start; empty when nothing fits."""
    pool = [c for c in candidates if c.minutes > 0 and c.id not in skipped]
    out: list[GapRead] = []
    per_day: dict[date, int] = {}
    for start, end in sorted(gaps):
        start = max(start, now)
        evening = datetime.combine(start.date(), EVENING_START, start.tzinfo)
        end = min(end, evening)
        length = (end - start) / timedelta(minutes=1)
        if not MIN_GAP <= length <= MAX_GAP or per_day.get(start.date(), 0) >= MAX_PER_DAY:
            continue
        fitting = [c for c in pool if c.minutes <= length]
        if not fitting:
            continue
        best = min(fitting, key=lambda c: (-c.minutes, c.saved_at, c.id))
        pool.remove(best)
        per_day[start.date()] = per_day.get(start.date(), 0) + 1
        out.append(GapRead(best.id, best.minutes, start, end))
    return out


def reading_minutes(text: str) -> int:
    """Whole minutes (at least 1) to read `text`; 0 when it has no words."""
    words = len(text.split())
    return max(1, math.ceil(words / WORDS_PER_MINUTE)) if words else 0


@dataclass(frozen=True)
class GapReadView:
    id: str
    title: str
    url: str | None
    minutes: int
    start: datetime
    end: datetime


def _candidates(
    repo: Repository, settings: Settings
) -> tuple[list[Candidate], dict[str, tuple[str, str | None]]]:
    copies = repo.list_archive_copies()
    folder = Path(settings.archive_dir)
    out: list[Candidate] = []
    meta: dict[str, tuple[str, str | None]] = {}
    for r in repo.list_records("instapaper", "bookmark"):
        p = r.payload
        if p.get("gone") or p.get("archived") or p.get("folder") == "archive":
            continue
        if not r.external_id.isdigit() or int(r.external_id) not in copies:
            continue
        try:
            # The file name comes from the integer id only, never from the stored path.
            text = (folder / f"{int(r.external_id)}.txt").read_text(errors="replace")
        except OSError:
            continue
        minutes = reading_minutes(text)
        if minutes:
            out.append(Candidate(r.external_id, minutes, datetime.fromisoformat(p["saved_at"])))
            meta[r.external_id] = (p.get("title") or p.get("url") or "(untitled)", p.get("url"))
    return out, meta


def get_gap_reads(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    skipped: Collection[str] | None = None,
    days: int = GAP_READS_DAYS,
) -> list[GapReadView]:
    """Article offers for the free gaps of the next `days` days, sorted by gap start."""
    now = clock.now()
    if skipped is None:
        skipped = repo.gap_read_hidden(now)
    candidates, meta = _candidates(repo, settings)
    if not candidates:
        return []
    pencil = PencilSettings(tz=ZoneInfo(settings.timezone))
    gaps = free_gaps(busy_intervals(repo, settings, clock), days, pencil, now)
    return [
        GapReadView(r.id, meta[r.id][0], meta[r.id][1], r.minutes, r.start, r.end)
        for r in gap_reads(gaps, candidates, skipped, now)
    ]
