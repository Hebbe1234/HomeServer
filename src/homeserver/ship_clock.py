"""Ship clock facts and the daily sample computed from them (counts and hours only, no text)."""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from math import ceil, floor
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
    number: int = 0


@dataclass(frozen=True)
class CreatedIssue:
    number: int
    created_at: datetime
    needs_human: bool


@dataclass(frozen=True)
class ShipFacts:
    closed: list[ClosedIssue]
    merged: list[MergedPr]
    queue_length: int  # open agent-workable issues
    stalled_human: int  # open `needs-human` issues
    idea_children: list[int] = field(default_factory=list)  # child count per approved idea
    created: list[CreatedIssue] = field(default_factory=list)  # every issue (not PR) created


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


# Projection (Little's law: waiting time is queue length over throughput).
THROUGHPUT_DAYS = 14  # trailing window of daily samples
MIN_HISTORY_DAYS = 7  # fewer samples than this: not enough data
AMBER_DAYS = 7  # projected finish further away than this turns the queue amber
EMPTY_HINT = "The queue is empty: approve an idea so the agents have work."


@dataclass(frozen=True)
class DayPoint:
    """One stored daily sample, reduced to what the projection reads."""

    day: date
    closed_agent: int
    queue_length: int
    stalled_human: int
    avg_children: float | None


@dataclass(frozen=True)
class ShipClockProjection:
    status: str  # ok | not_enough_data | empty | no_throughput
    message: str
    hint: str | None
    throughput_per_day: float | None
    queue: int
    stalled_human: int
    days_low: int | None
    days_high: int | None
    finish_from: date | None
    finish_to: date | None
    amber: bool


def _empty(
    status: str, message: str, queue: int, stalled: int, **kw: object
) -> ShipClockProjection:
    values: dict[str, object] = {
        "hint": None,
        "throughput_per_day": None,
        "days_low": None,
        "days_high": None,
        "finish_from": None,
        "finish_to": None,
        "amber": False,
    }
    values.update(kw)
    return ShipClockProjection(status, message, queue=queue, stalled_human=stalled, **values)  # type: ignore[arg-type]


def project(samples: list[DayPoint], today: date, unexpanded_ideas: int = 0) -> ShipClockProjection:
    """Plain-language band for when the approved queue lands, from the trailing daily samples.

    The queue is the latest open agent-workable count plus `unexpanded_ideas` approved ideas
    that have no children yet, each counted at the average children per idea from history.
    """
    window = sorted(
        (s for s in samples if today - timedelta(days=THROUGHPUT_DAYS) < s.day <= today),
        key=lambda s: s.day,
    )
    if len(window) < MIN_HISTORY_DAYS:
        return _empty("not_enough_data", "Not enough data", 0, 0)
    latest = window[-1]
    children = next((s.avg_children for s in reversed(window) if s.avg_children), None) or 0.0
    queue = latest.queue_length + round(unexpanded_ideas * children)
    stalled = latest.stalled_human
    rate = sum(s.closed_agent for s in window) / len(window)
    waiting = f"; {stalled} waiting on you" if stalled else ""
    if queue == 0:
        return _empty(
            "empty",
            f"Nothing is queued{waiting}.",
            queue,
            stalled,
            hint=EMPTY_HINT,
            throughput_per_day=round(rate, 1),
        )
    if rate <= 0:
        return _empty(
            "no_throughput",
            f"{queue} issues queued but none shipped lately{waiting}.",
            queue,
            stalled,
            throughput_per_day=0.0,
        )
    days = queue / rate
    low = max(1, floor(days * 0.8))
    high = max(low, ceil(days))
    start, end = today + timedelta(days=low), today + timedelta(days=high)
    if days <= 1:
        when = "today"
    elif low == high:
        when = f"{end:%a}"
    else:
        when = f"{start:%a} to {end:%a}"
    message = (
        f"Everything approved lands {when}; {queue} issues queued, "
        f"about {f'{rate:.1f}'.removesuffix('.0')} a day{waiting}."
    )
    return ShipClockProjection(
        "ok",
        message,
        None,
        round(rate, 1),
        queue,
        stalled,
        low,
        high,
        start,
        end,
        days > AMBER_DAYS,
    )


@dataclass(frozen=True)
class WhatIf:
    ideas: int
    before: ShipClockProjection
    after: ShipClockProjection


def what_if(samples: list[DayPoint], today: date, ideas: int) -> WhatIf:
    """The band now and with `ideas` more approved ideas, each at the average children."""
    return WhatIf(ideas, project(samples, today), project(samples, today, ideas))
