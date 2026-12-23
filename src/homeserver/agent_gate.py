"""Optional token-budget check for the agent traffic light (#1639); pure, no I/O."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

Level = Literal["green", "amber", "red"]

FIVE_HOURS = timedelta(hours=5)
WEEK = timedelta(days=7)
AMBER_SHARE = 0.8


@dataclass(frozen=True)
class UsageBucket:
    """Input + output + cache-write tokens of one stored hourly usage bucket."""

    start: datetime
    tokens: int


@dataclass(frozen=True)
class BudgetVerdict:
    level: Level
    reason: str
    five_hour_tokens: int
    week_tokens: int


def _window_sum(buckets: list[UsageBucket], now: datetime, span: timedelta) -> int:
    return sum(b.tokens for b in buckets if now - span < b.start <= now)


def _judge(label: str, used: int, limit: int | None) -> tuple[Level, str] | None:
    if not limit or limit <= 0:
        return None
    pct = used * 100 // limit
    if used >= limit:
        return "red", f"{label} token budget used {pct}% (limit reached)"
    if used >= limit * AMBER_SHARE:
        return "amber", f"{label} token budget used {pct}%"
    return "green", f"{label} token budget within limit ({pct}%)"


def budget_verdict(
    buckets: list[UsageBucket],
    now: datetime,
    five_hour_limit: int | None,
    week_limit: int | None,
) -> BudgetVerdict:
    five = _window_sum(buckets, now, FIVE_HOURS)
    week = _window_sum(buckets, now, WEEK)
    judged = [
        j
        for j in (_judge("5-hour", five, five_hour_limit), _judge("7-day", week, week_limit))
        if j is not None
    ]
    if not judged:
        return BudgetVerdict("green", "budget check off", five, week)
    rank = {"green": 0, "amber": 1, "red": 2}
    level, reason = max(judged, key=lambda j: rank[j[0]])
    return BudgetVerdict(level, reason, five, week)
