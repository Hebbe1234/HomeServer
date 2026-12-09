"""Ship clock facts and the daily sample computed from them (counts and hours only, no text)."""

from dataclasses import dataclass, field
from datetime import date, datetime
from statistics import mean, median

WINDOW_DAYS = 30


@dataclass(frozen=True)
class ClosedIssue:
    number: int
    created_at: datetime
    closed_at: datetime
    needs_human: bool


@dataclass(frozen=True)
class MergedPr:
    closes: frozenset[int]
    created_at: datetime
    merged_at: datetime


@dataclass(frozen=True)
class ShipFacts:
    closed: list[ClosedIssue]
    merged: list[MergedPr]
    queue_length: int  # open agent-workable issues
    stalled_human: int  # open `needs-human` issues
    idea_children: list[int] = field(default_factory=list)  # child count per approved idea


@dataclass(frozen=True)
class ShipSample:
    sample_date: date
    closed_agent: int
    closed_human: int
    median_merge_hours: float | None
    median_start_hours: float | None
    queue_length: int
    stalled_human: int
    avg_children: float | None


def _hours(start: datetime, end: datetime) -> float:
    return round((end - start).total_seconds() / 3600, 2)


def compute_sample(facts: ShipFacts, now: datetime) -> ShipSample:
    """Today's (UTC) closed counts, trailing-window medians and the current queue."""
    today = now.date()
    closed_agent = sum(1 for c in facts.closed if c.closed_at.date() == today and not c.needs_human)
    closed_human = sum(1 for c in facts.closed if c.closed_at.date() == today and c.needs_human)
    created = {c.number: c.created_at for c in facts.closed}
    merge_hours: list[float] = []
    start_hours: list[float] = []
    for pr in facts.merged:
        if (now - pr.merged_at).days >= WINDOW_DAYS:
            continue
        for number in pr.closes:
            if number in created:
                merge_hours.append(_hours(created[number], pr.merged_at))
                start_hours.append(_hours(created[number], pr.created_at))
    return ShipSample(
        sample_date=today,
        closed_agent=closed_agent,
        closed_human=closed_human,
        median_merge_hours=round(median(merge_hours), 2) if merge_hours else None,
        median_start_hours=round(median(start_hours), 2) if start_hours else None,
        queue_length=facts.queue_length,
        stalled_human=facts.stalled_human,
        avg_children=round(mean(facts.idea_children), 2) if facts.idea_children else None,
    )
