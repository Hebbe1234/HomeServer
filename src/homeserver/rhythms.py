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
from dataclasses import dataclass
from datetime import date
from typing import Literal
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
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


def _regular_interval(days: list[date]) -> float | None:
    """The median interval when the days form a steady rhythm, else None."""
    if len(days) < MIN_OCCURRENCES:
        return None
    gaps = [(b - a).days for a, b in itertools.pairwise(days)]
    median = statistics.median(gaps)
    if not MIN_INTERVAL_DAYS <= median <= MAX_INTERVAL_DAYS:
        return None
    mad = statistics.median(abs(g - median) for g in gaps)
    if mad / median > MAX_RELATIVE_MAD:
        return None
    return float(median)


def _rhythms(clusters: list[Cluster], today: date, source: Source) -> list[Rhythm]:
    found = []
    for c in clusters:
        typical = _regular_interval(c.days)
        if typical is None:
            continue
        last = c.days[-1]
        found.append(
            Rhythm(
                c.title,
                typical,
                last,
                round((today - last).days / typical, 2),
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
) -> list[Rhythm]:
    """Rhythms whose overdue ratio exceeds `min_ratio`, most overdue first.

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
    rhythms = _rhythms(calendar_clusters, today, "calendar") + _rhythms(
        todoist_clusters, today, "todoist"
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


def get_overdue_rhythms(
    repo: Repository, settings: Settings, clock: Clock, min_ratio: float = OVERDUE_RATIO
) -> list[Rhythm]:
    tz = ZoneInfo(settings.timezone)
    today = clock.now().astimezone(tz).date()
    muted = repo.list_muted_rhythms()
    found = detect_overdue(
        _calendar_occurrences(repo, tz), _todoist_occurrences(repo, tz), today, min_ratio
    )
    return [r for r in found if r.key not in muted]
