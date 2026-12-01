"""UI engagement: per card, how often it was seen versus acted on, and which cards are dead.

Pure: takes the daily roll-ups of `ui_event_daily` as (day, card, kind, count) rows. A card is
dead when, over the window, it was seen at least MIN_VIEWS times, never acted on, is past its
grace period (counted from the first day it was ever seen) and is not protected.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

WINDOW_DAYS = 28
MIN_VIEWS = 20
GRACE = timedelta(days=21)
# Kinds that count as the owner doing something with a card (swipe and close do not).
ACTION_KINDS = frozenset({"tap", "open", "complete"})
# Cards that must never be listed as dead: they matter even when nobody acts on them.
PROTECTED = frozenset({"server-health", "library", "welfare", "source-failures"})

Row = tuple[date, str, str, int]


@dataclass(frozen=True)
class CardEngagement:
    card: str
    views: int
    actions: int
    action_rate: float
    first_seen: date
    protected: bool
    dead: bool


def engagement(
    rows: Iterable[Row],
    today: date,
    grace: timedelta = GRACE,
    window_days: int = WINDOW_DAYS,
    min_views: int = MIN_VIEWS,
    protected: frozenset[str] = PROTECTED,
) -> list[CardEngagement]:
    """Rank cards: dead ones first, then by views (most first), then by name."""
    start = today - timedelta(days=window_days - 1)
    views: dict[str, int] = defaultdict(int)
    actions: dict[str, int] = defaultdict(int)
    first: dict[str, date] = {}
    for day, card, kind, count in rows:
        if card not in first or day < first[card]:
            first[card] = day
        if day < start or day > today:
            continue
        if kind == "view":
            views[card] += count
        elif kind in ACTION_KINDS:
            actions[card] += count
    out = []
    for card, seen in first.items():
        v, a = views[card], actions[card]
        is_protected = card in protected
        dead = v >= min_views and a == 0 and today - seen >= grace and not is_protected
        out.append(CardEngagement(card, v, a, a / v if v else 0.0, seen, is_protected, dead))
    out.sort(key=lambda c: (not c.dead, -c.views, c.card))
    return out
