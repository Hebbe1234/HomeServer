"""Overdue rhythms: things done at a steady interval (haircut, dentist, car service) without a
recurring entry. Pure detection over (title, day) occurrences plus a loader over stored records.

Titles are normalised (lowercase, no digits/times/dates, no trailing names after "with"/"med"),
clustered by token-set similarity, and a cluster is a rhythm when it has at least 3 distinct days,
a median interval of 7-400 days and a relative MAD (median absolute deviation over median) of at
most 0.25. The overdue ratio is days since the last occurrence over the median interval.
"""

import itertools
import re
import statistics
from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.daykind import holiday_days
from homeserver.gaps import incomplete_days, incomplete_note
from homeserver.history import completions_from_snapshots
from homeserver.store.repo import Repository

MIN_OCCURRENCES = 3
MIN_INTERVAL_DAYS = 7
MAX_INTERVAL_DAYS = 400
MAX_RELATIVE_MAD = 0.25
OVERDUE_RATIO = 1.3
SIMILARITY = 0.6

Source = Literal["calendar", "todoist"]

_CUT = re.compile(r"\s(?:with|med|hos|w/|@|-)\s.*$")
_NON_WORD = re.compile(r"[^\w\s]|\d|_")
_STOP = frozenset({"a", "an", "the", "at", "to", "og", "and", "of", "for"})


@dataclass(frozen=True)
class Rhythm:
    title: str
    typical_days: float
    last_seen: date
    overdue_ratio: float
    source: Source
    key: str = ""  # normalised cluster key, used to mute the rhythm


@dataclass(frozen=True)
class Cluster:
    tokens: frozenset[str]
    title: str
    days: list[date]  # distinct, ascending


def cluster_key(tokens: frozenset[str]) -> str:
    """Stable key of a cluster: its sorted tokens joined by "-" (tokens hold only word chars)."""
    return "-".join(sorted(tokens))[:200]


def normalise(title: str) -> frozenset[str]:
    """Token set of a title with times, dates, digits, punctuation and trailing names removed."""
    text = _CUT.sub("", f" {title.casefold()} ".strip())
    words = _NON_WORD.sub(" ", text).split()
    return frozenset(w for w in words if len(w) > 1 and w not in _STOP)


def _similar(a: frozenset[str], b: frozenset[str]) -> bool:
    return bool(a) and bool(b) and len(a & b) / len(a | b) >= SIMILARITY


def titles_match(a: str, b: str) -> bool:
    """Whether two titles belong to the same rhythm cluster."""
    return _similar(normalise(a), normalise(b))


def cluster_titles(occurrences: list[tuple[str, date]]) -> list[Cluster]:
    """Group occurrences whose normalised titles are similar to the cluster's first title."""
    groups: list[tuple[frozenset[str], list[tuple[str, date]]]] = []
    for title, day in sorted(occurrences, key=lambda o: o[1]):
        tokens = normalise(title)
        if not tokens:
            continue
        for key, members in groups:
            if _similar(key, tokens):
                members.append((title, day))
                break
        else:
            groups.append((tokens, [(title, day)]))
    clusters = []
    for key, members in groups:
        counts = Counter(t.strip() for t, _ in members)
        title = min(counts, key=lambda t: (-counts[t], len(t), t))
        clusters.append(Cluster(key, title, sorted({d for _, d in members})))
    return clusters


def _span(a: date, b: date, skip: Collection[date]) -> int:
    """Days from a to b, not counting `skip` days (days the source has no data for)."""
    return (b - a).days - sum(1 for d in skip if a < d <= b)


def _regular_interval(days: list[date], skip: Collection[date] = ()) -> float | None:
    """The median interval when the days form a steady rhythm, else None."""
    if len(days) < MIN_OCCURRENCES:
        return None
    gaps = [_span(a, b, skip) for a, b in itertools.pairwise(days)]
    median = statistics.median(gaps)
    if not MIN_INTERVAL_DAYS <= median <= MAX_INTERVAL_DAYS:
        return None
    mad = statistics.median(abs(g - median) for g in gaps)
    if mad / median > MAX_RELATIVE_MAD:
        return None
    return float(median)


def _rhythms(
    clusters: list[Cluster], today: date, source: Source, skip: Collection[date] = ()
) -> list[Rhythm]:
    found = []
    for c in clusters:
        typical = _regular_interval(c.days, skip)
        if typical is None:
            continue
        last = c.days[-1]
        found.append(
            Rhythm(
                c.title,
                typical,
                last,
                round(_span(last, today, skip) / typical, 2),
                source,
                cluster_key(c.tokens),
            )
        )
    return found


def detect_overdue(
    calendar: list[tuple[str, date]],
    todoist: list[tuple[str, date]],
    today: date,
    min_ratio: float = OVERDUE_RATIO,
    skip_calendar: Collection[date] = (),
    skip_todoist: Collection[date] = (),
) -> list[Rhythm]:
    """Rhythms whose overdue ratio exceeds `min_ratio`, most overdue first.

    Days in `skip_calendar` / `skip_todoist` (data missing for that source) do not count towards
    intervals or the time since the last occurrence.

    Calendar clusters win; a Todoist completion cluster is only used when no calendar cluster
    with enough occurrences has a similar title. Occurrences after `today` are ignored.
    """
    calendar_clusters = cluster_titles([o for o in calendar if o[1] <= today])
    covered = [c.tokens for c in calendar_clusters if len(c.days) >= MIN_OCCURRENCES]
    todoist_clusters = [
        c
        for c in cluster_titles([o for o in todoist if o[1] <= today])
        if not any(_similar(c.tokens, k) for k in covered)
    ]
    rhythms = _rhythms(calendar_clusters, today, "calendar", skip_calendar) + _rhythms(
        todoist_clusters, today, "todoist", skip_todoist
    )
    overdue = [r for r in rhythms if r.overdue_ratio > min_ratio]
    overdue.sort(key=lambda r: (-r.overdue_ratio, r.title))
    return overdue


def _calendar_occurrences(repo: Repository, tz: ZoneInfo) -> list[tuple[str, date]]:
    found = []
    for r in repo.list_records("gcal", "event_history"):
        if r.payload.get("all_day"):
            day = date.fromisoformat(str(r.payload["start"])[:10])
        else:
            day = r.observed_at.astimezone(tz).date()
        found.append((str(r.payload.get("summary") or ""), day))
    return found


def _todoist_occurrences(repo: Repository, tz: ZoneInfo) -> list[tuple[str, date]]:
    found = [
        (str(r.payload.get("content") or ""), r.observed_at.astimezone(tz).date())
        for r in repo.list_records("todoist", "task_completed")
    ]
    snapshots = [
        (r.observed_at, list(r.payload["tasks"]))
        for r in repo.list_records("todoist", "task_snapshot")
    ]
    found += [
        (c.content, c.completed_at.astimezone(tz).date())
        for c in completions_from_snapshots(snapshots)
    ]
    return found


_SOURCES = {"calendar": "gcal", "todoist": "todoist"}
_LOOKBACK = timedelta(days=400)


def _skipped(
    repo: Repository, settings: Settings, clock: Clock, today: date
) -> dict[str, set[date]]:
    return {
        name: incomplete_days(repo, settings, clock, src, today - _LOOKBACK, today)
        for name, src in _SOURCES.items()
    }


def rhythm_notes(repo: Repository, settings: Settings, clock: Clock) -> list[str]:
    """Notes on days left out of the rhythm analysis because gcal or todoist data was incomplete."""
    tz = ZoneInfo(settings.timezone)
    skips = _skipped(repo, settings, clock, clock.now().astimezone(tz).date())
    notes = (incomplete_note(src, len(skips[name])) for name, src in _SOURCES.items())
    return [n for n in notes if n]


def get_overdue_rhythms(
    repo: Repository, settings: Settings, clock: Clock, min_ratio: float = OVERDUE_RATIO
) -> list[Rhythm]:
    tz = ZoneInfo(settings.timezone)
    today = clock.now().astimezone(tz).date()
    muted = repo.list_muted_rhythms()
    skips = _skipped(repo, settings, clock, today)
    # Public holidays are not days you could have done the thing: like days without data they do
    # not count towards intervals or the time since the last occurrence.
    holidays = holiday_days(repo.session, today - _LOOKBACK, today)
    found = detect_overdue(
        _calendar_occurrences(repo, tz),
        _todoist_occurrences(repo, tz),
        today,
        min_ratio,
        skips["calendar"] | holidays,
        skips["todoist"] | holidays,
    )
    restarts = {
        o.item_id: o.resolved_at.astimezone(tz).date()
        for o in repo.list_fresh_start_offers()
        if o.item_kind == "rhythm" and o.status == "restarted" and o.resolved_at is not None
    }
    out = []
    for r in found:
        if r.key in muted:
            continue
        since = restarts.get(r.key)
        if since is not None and since > r.last_seen:  # a fresh start reset the clock
            ratio = (today - since).days / r.typical_days
            if ratio <= min_ratio:
                continue
            r = replace(r, last_seen=since, overdue_ratio=ratio)
        out.append(r)
    out.sort(key=lambda r: (-r.overdue_ratio, r.title))
    return out
