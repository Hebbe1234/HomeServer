"""Agent yield: what each scheduled agent run cost in tokens and what it shipped (pure join).

Everything here is an estimate and says so. Tokens come from hourly Claude usage buckets,
apportioned by how much of the hour a run covered; interactive sessions that overlapped a run are
included in those buckets and cannot be told apart. Shipped counts come from GitHub events whose
timestamps fall inside the run window plus a short grace for the janitor/merger lag. Numbers only,
never text.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from statistics import median
from zoneinfo import ZoneInfo

GRACE = timedelta(minutes=10)
MEDIAN_WINDOW = timedelta(days=28)
NOTE = (
    "Approximate: tokens are apportioned from hourly usage and include interactive sessions "
    "that overlapped a run; shipped counts are events inside the run window plus 10 minutes."
)
# The outcome each agent type is judged on.
PRIMARY = {
    "autopilot": "merged_prs",
    "merger": "merged_prs",
    "janitor": "closed_issues",
    "breakdown": "created_issues",
    "ideas": "created_issues",
}
_HOUR = timedelta(hours=1)


@dataclass(frozen=True)
class RunWindow:
    agent: str
    start: datetime
    end: datetime | None  # None while the run is going
    exit_code: int | None


@dataclass(frozen=True)
class UsageHour:
    start: datetime  # the start of the hour bucket
    tokens: int


@dataclass(frozen=True)
class YieldEvent:
    kind: str  # merged_pr | closed_issue | created_issue
    number: int
    at: datetime
    needs_human: bool


@dataclass(frozen=True)
class SkipTick:
    """A tick the traffic light skipped (time only; the reason class is not needed here)."""

    agent: str
    at: datetime


@dataclass(frozen=True)
class RunYield:
    agent: str
    start: datetime
    end: datetime
    running: bool
    exit_code: int | None
    tokens: int
    merged_prs: int
    closed_issues: int
    created_issues: int
    shipped: int
    tokens_per_shipped: int | None
    overlap: bool
    idle_burn: bool


@dataclass(frozen=True)
class WeekYield:
    week_start: date  # Monday in the home zone
    runs: int
    tokens: int
    merged_prs: int
    closed_issues: int
    created_issues: int
    tokens_per_merged_pr: int | None
    idle_burn_runs: int


@dataclass(frozen=True)
class AgentYield:
    agent: str
    runs: int
    tokens: int
    merged_prs: int
    closed_issues: int
    created_issues: int
    tokens_per_merged_pr: int | None
    idle_burn_runs: int
    weeks: list[WeekYield] = field(default_factory=list)
    skipped_ticks: int = 0  # ticks the traffic light skipped inside the window


@dataclass(frozen=True)
class YieldResult:
    runs: list[RunYield]
    agents: list[AgentYield]
    approximate: bool
    note: str


def apportion_tokens(usage: list[UsageHour], start: datetime, end: datetime) -> int:
    """Tokens of the hour buckets, each weighted by the share of its hour inside [start, end)."""
    if end <= start:
        return 0
    total = 0.0
    for u in usage:
        overlap = min(end, u.start + _HOUR) - max(start, u.start)
        if overlap > timedelta(0):
            total += u.tokens * (overlap / _HOUR)
    return round(total)


def _ratio(tokens: int, count: int) -> int | None:
    return round(tokens / count) if count and tokens else None


def _week_start(at: datetime, tz: ZoneInfo) -> date:
    day = at.astimezone(tz).date()
    return day - timedelta(days=day.weekday())


def compute_yield(
    runs: list[RunWindow],
    usage: list[UsageHour],
    events: list[YieldEvent],
    now: datetime,
    days: int,
    tz: ZoneInfo,
    skips: Sequence[SkipTick] = (),
) -> YieldResult:
    """Per-run yield for the last `days`, plus per-agent and per-week aggregates.

    `runs` may reach back further than `days`: the idle-burn median looks at four weeks.
    """
    spans = [(r, r.start, r.end if r.end is not None else now) for r in runs]
    tokens = {id(r): apportion_tokens(usage, s, e) for r, s, e in spans}
    medians: dict[str, float] = {}
    for agent in {r.agent for r in runs}:
        done = [
            tokens[id(r)]
            for r, s, _ in spans
            if r.agent == agent and r.end is not None and s >= now - MEDIAN_WINDOW
        ]
        if done:
            medians[agent] = median(done)

    since = now - timedelta(days=days)
    rows: list[RunYield] = []
    for r, s, e in spans:
        if s < since:
            continue
        inside = [ev for ev in events if s <= ev.at <= e + GRACE]
        counts = {
            k: sum(1 for ev in inside if ev.kind == k)
            for k in ("merged_pr", "closed_issue", "created_issue")
        }
        merged, closed, created = (
            counts["merged_pr"],
            counts["closed_issue"],
            counts["created_issue"],
        )
        shipped = {"merged_prs": merged, "closed_issues": closed, "created_issues": created}[
            PRIMARY.get(r.agent, "merged_prs")
        ]
        tok = tokens[id(r)]
        running = r.end is None
        rows.append(
            RunYield(
                agent=r.agent,
                start=s,
                end=e,
                running=running,
                exit_code=r.exit_code,
                tokens=tok,
                merged_prs=merged,
                closed_issues=closed,
                created_issues=created,
                shipped=shipped,
                tokens_per_shipped=_ratio(tok, shipped),
                overlap=any(o is not r and s < oe and os < e for o, os, oe in spans),
                idle_burn=not running and shipped == 0 and tok > medians.get(r.agent, tok),
            )
        )
    rows.sort(key=lambda x: (x.start, x.agent))

    agents: list[AgentYield] = []
    skipped = Counter(k.agent for k in skips if since <= k.at <= now)
    for agent in sorted({x.agent for x in rows} | set(skipped)):
        mine = [x for x in rows if x.agent == agent]
        weeks: list[WeekYield] = []
        for wk in sorted({_week_start(x.start, tz) for x in mine}):
            w = [x for x in mine if _week_start(x.start, tz) == wk]
            wt, wm = sum(x.tokens for x in w), sum(x.merged_prs for x in w)
            weeks.append(
                WeekYield(
                    wk,
                    len(w),
                    wt,
                    wm,
                    sum(x.closed_issues for x in w),
                    sum(x.created_issues for x in w),
                    _ratio(wt, wm),
                    sum(1 for x in w if x.idle_burn),
                )
            )
        total, merged = sum(x.tokens for x in mine), sum(x.merged_prs for x in mine)
        agents.append(
            AgentYield(
                agent,
                len(mine),
                total,
                merged,
                sum(x.closed_issues for x in mine),
                sum(x.created_issues for x in mine),
                _ratio(total, merged),
                sum(1 for x in mine if x.idle_burn),
                weeks,
                skipped[agent],
            )
        )
    return YieldResult(rows, agents, True, NOTE)


def _tokens(n: int) -> str:
    if n >= 100_000:
        return f"{n / 1_000_000:.1f}M"
    return f"{round(n / 1000)}k" if n >= 1000 else str(n)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def yield_review_text(result: YieldResult) -> str | None:
    """'autopilot 4.1M tokens, 3 PRs; ideas 0.6M tokens, 6 issues' plus the idle-burn count."""
    if not result.agents:
        return None
    parts = []
    for a in sorted(result.agents, key=lambda x: (-x.tokens, x.agent)):
        kind = PRIMARY.get(a.agent, "merged_prs")
        if kind == "merged_prs":
            what = _plural(a.merged_prs, "PR")
        elif kind == "closed_issues":
            what = f"{_plural(a.closed_issues, 'issue')} closed"
        else:
            what = _plural(a.created_issues, "issue")
        parts.append(f"{a.agent} {_tokens(a.tokens)} tokens, {what}")
    line = "; ".join(parts)
    burn = sum(a.idle_burn_runs for a in result.agents)
    return f"{line}; {_plural(burn, 'idle-burn run')}" if burn else line
