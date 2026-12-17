"""Breaking news rules: what is active, how long a dismissal lasts (issue #404).

Items come from the `news` source (see docs/news-sources.md). Only the rules live here; storage is
in the repository and the HTTP/MCP layers are thin.
"""

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

# Items published longer ago than this are not shown; a dismissal is remembered this long.
ACTIVE_WINDOW = timedelta(hours=3)
DISMISS_TTL = timedelta(hours=24)


@dataclass(frozen=True)
class BreakingCandidate:
    link: str
    title: str
    source: str
    published: datetime  # timezone-aware


def item_id(link: str) -> str:
    """A short stable id for an item, derived from its link (the record's key)."""
    return hashlib.sha256(link.encode()).hexdigest()[:16]


def is_dismissal_live(dismissed_at: datetime, now: datetime) -> bool:
    return now - dismissed_at < DISMISS_TTL


def active_items(
    candidates: list[BreakingCandidate], dismissed: set[str], now: datetime
) -> list[dict[str, Any]]:
    """Items published within 3 hours and not dismissed, newest first, with minutes since."""
    shown = [
        c
        for c in candidates
        if now - c.published <= ACTIVE_WINDOW and item_id(c.link) not in dismissed
    ]
    shown.sort(key=lambda c: c.published, reverse=True)
    return [
        {
            "id": item_id(c.link),
            "title": c.title,
            "link": c.link,
            "source": c.source,
            "published": c.published.isoformat(),
            "minutes_ago": max(0, int((now - c.published).total_seconds() // 60)),
        }
        for c in shown
    ]
