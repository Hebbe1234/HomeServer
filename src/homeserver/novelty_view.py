"""Rut detector read side: the latest novelty index, the stalest area and the low-novelty streak.

Reads the weekly snapshots written by novelty_job. The Day-screen note and the What's on nudge
appear only after LOW_WEEKS consecutive weeks with an overall index below LOW_INDEX.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import select

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.novelty import DomainScore, overall_index, stalest_domain
from homeserver.queries import get_whats_on
from homeserver.store.models import NoveltySnapshotRow
from homeserver.store.repo import Repository

LOW_INDEX = 0.15
LOW_WEEKS = 3
HISTORY_WEEKS = 12
STALE_AFTER_DAYS = 14  # newest snapshot older than this: the job has stopped
NUDGE_DAYS = 14

Status = Literal["ok", "stale", "unknown"]

LABELS = {
    "calendar": "calendar items",
    "films": "films",
    "books": "authors",
    "activities": "activities",
}

Snapshots = dict[date, dict[str, DomainScore]]  # week_start (Monday) -> domain -> score


@dataclass(frozen=True)
class NoveltyNudge:
    title: str
    venue: str
    start: str  # ISO, home zone
    url: str | None


@dataclass(frozen=True)
class NoveltyDomain:
    domain: str
    index: float
    new: int
    distinct: int


@dataclass(frozen=True)
class NoveltyResult:
    status: Status
    week_start: date | None = None
    index: float | None = None
    domains: list[NoveltyDomain] | None = None
    stalest: str | None = None
    line: str | None = None  # the weekly review line
    low_weeks: int = 0  # consecutive weeks up to the latest below LOW_INDEX
    note: str | None = None  # Day-screen line, only after LOW_WEEKS low weeks
    nudge: NoveltyNudge | None = None


def _weeks_without_new(snapshots: Snapshots, latest: date, domain: str) -> int:
    weeks = 0
    week = latest
    while (s := snapshots.get(week, {}).get(domain)) is not None and s.new == 0:
        weeks += 1
        week -= timedelta(days=7)
    return weeks


def _line(snapshots: Snapshots, latest: date, index: float, domain: str) -> str:
    score = snapshots[latest][domain]
    label = LABELS.get(domain, domain)
    if score.new == 0:
        weeks = _weeks_without_new(snapshots, latest, domain)
        span = f"in {weeks} weeks" if weeks > 1 else "in the last 30 days"
        detail = f"0 new {label} {span}"
    else:
        detail = f"{score.new} of {score.distinct} {label} were new in the last 30 days"
    return f"Novelty index {index:.2f} (1 is all new); stalest: {detail}"


def _low_weeks(snapshots: Snapshots, latest: date) -> int:
    count = 0
    week = latest
    while week in snapshots:
        index = overall_index(snapshots[week])
        if index is None or index >= LOW_INDEX:
            break
        count += 1
        week -= timedelta(days=7)
    return count


def build_novelty(snapshots: Snapshots, today: date) -> NoveltyResult:
    """Pure part: judge the stored snapshots as of `today` (a local date)."""
    if not snapshots:
        return NoveltyResult(status="unknown")
    latest = max(snapshots)
    if today - latest > timedelta(days=STALE_AFTER_DAYS):
        return NoveltyResult(status="stale", week_start=latest)
    scores = snapshots[latest]
    index = overall_index(scores)
    stalest = stalest_domain(scores)
    if index is None or stalest is None:
        return NoveltyResult(status="unknown")
    low = _low_weeks(snapshots, latest)
    line = _line(snapshots, latest, index, stalest)
    note = None
    if low >= LOW_WEEKS:
        note = f"Novelty has been low for {low} weeks. {line}"
    return NoveltyResult(
        status="ok",
        week_start=latest,
        index=index,
        domains=[NoveltyDomain(d, s.index, s.new, s.distinct) for d, s in sorted(scores.items())],
        stalest=stalest,
        line=line,
        low_weeks=low,
        note=note,
    )


def load_snapshots(repo: Repository, today: date) -> Snapshots:
    since = today - timedelta(weeks=HISTORY_WEEKS)
    rows = repo.session.scalars(
        select(NoveltySnapshotRow).where(NoveltySnapshotRow.week_start >= since)
    )
    out: Snapshots = {}
    for r in rows:
        out.setdefault(r.week_start, {})[r.domain] = DomainScore(r.new, r.distinct, r.index)
    return out


def _nudge(repo: Repository, settings: Settings, clock: Clock) -> NoveltyNudge | None:
    """The soonest upcoming What's on event within NUDGE_DAYS that is not a seen film."""
    result = get_whats_on(repo, settings, clock)
    if result is None or result.stale:
        return None
    horizon = clock.now() + timedelta(days=NUDGE_DAYS)
    for e in result.events:
        if e.start <= horizon and not e.seen:
            return NoveltyNudge(e.title, e.venue, e.start.isoformat(), e.url)
    return None


def get_novelty(repo: Repository, settings: Settings, clock: Clock) -> NoveltyResult:
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    result = build_novelty(load_snapshots(repo, today), today)
    if result.note is None:
        return result
    return NoveltyResult(**{**vars(result), "nudge": _nudge(repo, settings, clock)})


def novelty_line(repo: Repository, as_of: date) -> str | None:
    """The weekly review line as of the review week's last day; None without data near it."""
    snapshots = {w: s for w, s in load_snapshots(repo, as_of).items() if w <= as_of}
    return build_novelty(snapshots, as_of).line
