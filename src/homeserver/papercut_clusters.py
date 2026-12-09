"""Papercut clusters: group annoyances by where they happened and file the ones that recur.

Pure rules, no I/O. A cluster is keyed by screen/card, or by the first keyword of the text when
no screen was recorded. A cluster is filed as an issue once its papercuts fall in three distinct
ISO weeks (local time) inside the last 60 days; papercuts older than that no longer count, so
one-offs age out. Dismissed papercuts still count: dismissing only clears the Admin inbox.
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.store.repo import Papercut

CUT_WINDOW_DAYS = 60
FILE_AFTER_WEEKS = 3

# Words too common to say where something hurt (English and Danish).
_STOP_TEXT = (
    "this that with have from your there they them then than when what just very much "
    "again always never still keeps keep into over also only some more like does doesnt "
    "dont cant isnt wont should would could about after before every hver ikke bare "
    "meget igen altid aldrig stadig denne dette med har til fra der det den som kan "
    "skal ville kunne efter inden alle noget"
)
_STOP = frozenset(w for w in _STOP_TEXT.split(" "))
_WORD = re.compile(r"[a-zæøå]{4,}")


@dataclass(frozen=True)
class Cut:
    id: int
    created_at: datetime
    screen: str | None
    card: str | None
    text: str | None


def to_cut(p: Papercut) -> Cut:
    return Cut(p.id, p.created_at, p.screen, p.card, p.text)


@dataclass(frozen=True)
class Cluster:
    key: str
    cuts: list[Cut]
    weeks: int


def cluster_key(cut: Cut) -> str:
    if cut.screen and cut.card:
        return f"{cut.screen}/{cut.card}"
    if cut.screen:
        return cut.screen
    if cut.card:
        return cut.card
    for word in _WORD.findall((cut.text or "").lower()):
        if word not in _STOP:
            return f"kw:{word}"
    return "unknown"


def _week(cut: Cut, tz: ZoneInfo) -> tuple[int, int]:
    iso = cut.created_at.astimezone(tz).isocalendar()
    return (iso.year, iso.week)


def _clusters(cuts: list[Cut], tz: ZoneInfo) -> list[Cluster]:
    grouped: dict[str, list[Cut]] = defaultdict(list)
    for c in sorted(cuts, key=lambda c: (c.created_at, c.id)):
        grouped[cluster_key(c)].append(c)
    return [
        Cluster(key, members, len({_week(c, tz) for c in members}))
        for key, members in sorted(grouped.items())
    ]


def due_clusters(cuts: list[Cut], now: datetime, tz: ZoneInfo, filed: set[str]) -> list[Cluster]:
    """Clusters in three or more distinct ISO weeks within the window that are not filed yet."""
    since = now - timedelta(days=CUT_WINDOW_DAYS)
    recent = [c for c in cuts if c.created_at >= since]
    return [c for c in _clusters(recent, tz) if c.weeks >= FILE_AFTER_WEEKS and c.key not in filed]


def review_line(cuts: list[Cut], week_start: date, tz: ZoneInfo) -> str | None:
    """'3 papercuts, 1 recurring' for the Monday-Sunday week; None when none were logged.

    Recurring: a cluster with a papercut that week and papercuts in at least one other week.
    """
    this_week = (week_start.isocalendar().year, week_start.isocalendar().week)
    count = sum(1 for c in cuts if _week(c, tz) == this_week)
    if count == 0:
        return None
    recurring = sum(
        1
        for cl in _clusters(cuts, tz)
        if cl.weeks >= 2 and any(_week(c, tz) == this_week for c in cl.cuts)
    )
    return f"{count} papercut{'' if count == 1 else 's'}, {recurring} recurring"
