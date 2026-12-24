"""Folketing watch: which bills touch the owner's topics, and whether they moved.

Pure functions; the poll and the stored records are in `sources/folketing/source.py`.
Data: the Danish Parliament's open data (Folketinget), see docs/folketing.md.
"""

from collections.abc import Iterable, Mapping
from typing import Any

from homeserver.sources.folketing.client import Bill

MIN_CATEGORY_NAME_LENGTH = 4  # shorter budget category names would match half the statute book


def parse_topics(raw: str) -> list[str]:
    """A comma separated setting as a clean list: trimmed, no empties, no repeats."""
    return unique_topics(part for part in raw.split(","))


def unique_topics(candidates: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    topics: list[str] = []
    for candidate in candidates:
        topic = candidate.strip()
        if topic and topic.casefold() not in seen:
            seen.add(topic.casefold())
            topics.append(topic)
    return topics


def category_topics(names: Iterable[str]) -> list[str]:
    """Budget category names usable as topics (long enough to be specific)."""
    return [n.strip() for n in names if len(n.strip()) >= MIN_CATEGORY_NAME_LENGTH]


def match(bill: Bill, topics: Iterable[str]) -> list[str]:
    """The topics (in the given order) found case-insensitively in the bill's title or summary."""
    haystack = f"{bill.title}\n{bill.summary}".casefold()
    return [t for t in topics if t.strip() and t.strip().casefold() in haystack]


def changed(previous: Mapping[str, Any] | None, current: Bill) -> bool:
    """Whether the bill is new to us, or its stage or next vote date differs from `previous`
    (the stored bill payload)."""
    if previous is None:
        return True
    next_vote = current.next_vote.isoformat() if current.next_vote else None
    return previous.get("status_id") != current.status_id or previous.get("next_vote") != next_vote
