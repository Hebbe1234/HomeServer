"""Folketing watch: which bills touch the owner's topics, and whether they moved.

Pure functions; the poll and the stored records are in `sources/folketing/source.py`.
Data: the Danish Parliament's open data (Folketinget), see docs/folketing.md.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from homeserver.sources.folketing.client import Bill
from homeserver.store.repo import Repository

SOURCE = "folketing"
REVIEW_BILLS_NAMED = 2
TITLE_MAX = 90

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


@dataclass(frozen=True)
class StageStep:
    status: str
    next_vote: date | None
    changed_at: datetime


@dataclass(frozen=True)
class WatchedBill:
    id: int
    number: str
    title: str
    status: str
    next_vote: date | None
    matched_topics: list[str]
    changed_at: datetime
    history: list[StageStep]  # every stage or next-vote change seen, newest first


def _day(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def _moment(value: object, fallback: datetime) -> datetime:
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return fallback


def watched_bills(repo: Repository) -> list[WatchedBill]:
    """The bills the source watches, newest change first, each with its stage history."""
    steps: dict[int, list[StageStep]] = {}
    for record in repo.list_records(SOURCE, "stage_change"):
        p = record.payload
        bill_id = p.get("id")
        if isinstance(bill_id, int):
            steps.setdefault(bill_id, []).append(
                StageStep(str(p.get("status", "")), _day(p.get("next_vote")), record.observed_at)
            )
    bills: list[WatchedBill] = []
    for record in repo.list_records(SOURCE, "bill"):
        p = record.payload
        bill_id = p.get("id")
        if not isinstance(bill_id, int):
            continue
        topics = p.get("matched_topics")
        bills.append(
            WatchedBill(
                id=bill_id,
                number=str(p.get("number", "")),
                title=str(p.get("title", "")),
                status=str(p.get("status", "")),
                next_vote=_day(p.get("next_vote")),
                matched_topics=[str(t) for t in topics] if isinstance(topics, list) else [],
                changed_at=_moment(p.get("changed_at"), record.observed_at),
                history=sorted(steps.get(bill_id, []), key=lambda s: s.changed_at, reverse=True),
            )
        )
    return sorted(bills, key=lambda b: b.changed_at, reverse=True)


def changed_between(repo: Repository, start: datetime, end: datetime) -> list[WatchedBill]:
    """Watched bills whose last change falls in [start, end), newest first."""
    return [b for b in watched_bills(repo) if start <= b.changed_at < end]


def review_line(changed_bills: list[WatchedBill]) -> str | None:
    """One weekly-review line for bills that changed; None for none. Names at most two."""
    if not changed_bills:
        return None
    count = len(changed_bills)
    head = f"Folketinget: {count} {'sag' if count == 1 else 'sager'} rører dine emner, "
    named = []
    for bill in changed_bills[:REVIEW_BILLS_NAMED]:
        title = bill.title if len(bill.title) <= TITLE_MAX else bill.title[: TITLE_MAX - 1] + "…"
        text = f"{title} er i {bill.status}"
        if bill.next_vote is not None:
            text += f", næste afstemning {bill.next_vote.isoformat()}"
        named.append(text)
    rest = count - REVIEW_BILLS_NAMED
    return head + "; ".join(named) + (f" (+{rest} flere)" if rest > 0 else "")
