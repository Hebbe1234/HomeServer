"""What changed while you were away: shipped work, new records, source failures and recoveries.

New records leave out housekeeping kinds (samples, snapshots, run logs, readings).

`build_night_shift` is pure (fed plain data); `get_night_shift` gathers that data from the store.
Empty groups stay empty lists here; the API layer omits them.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.field_warnings import FieldWarning, get_field_warnings
from homeserver.sources.base import SourceStatus
from homeserver.squeeze import Squeezer, new_squeezer
from homeserver.store.repo import RECOVERY_KIND, RECOVERY_SOURCE, Repository

MAX_LOOKBACK = timedelta(days=14)
PR_KIND = "pull_request"  # github records: number, title, merged_at, closes (issue numbers)
ISSUE_KIND = "issue_closed"  # github records: number, title, closed_at
MAX_SHIPPED = 50
# Kinds that are housekeeping, not news: regular samples and snapshots, run logs, readings. They
# stay in the database but never count as "new" for the owner.
HOUSEKEEPING_KINDS = frozenset(
    {
        "agent_run", "agent_skip", "backup_size_sample", "current", "days_left", "dev_activity",
        "device", "drive_time", "kp", "merged_pr", "metrics", "observation", "observed_hours",
        "presence_change", "spot_price", "usage_hour", "usage_offset",
    }
)  # fmt: skip
SENSITIVE = ("financial", "health")  # exposure levels worth a Night shift line


class InvalidSince(ValueError):
    """`since` is in the future (or otherwise unusable)."""


@dataclass(frozen=True)
class Shipped:
    kind: Literal["pr", "issue"]
    number: int
    title: str
    at: datetime
    closes: list[int]
    page: str = "github"


@dataclass(frozen=True)
class NewRecords:
    page: str  # the source page; equals the source name
    kind: str
    count: int


@dataclass(frozen=True)
class Failure:
    page: str
    error: str
    since: datetime | None  # last failed attempt


@dataclass(frozen=True)
class Recovery:
    page: str
    error: str
    failed_at: datetime
    recovered_at: datetime


@dataclass(frozen=True)
class FirstTouch:
    """A (client, tool) pair that first called a tool on financial or health data."""

    client: str
    tool: str
    sensitivity: str
    at: datetime

    @property
    def text(self) -> str:
        return f"{self.client} first used {self.tool} ({self.sensitivity} data)"


@dataclass(frozen=True)
class AgentSkip:
    """A tick an agent skipped because the traffic light was not green (reason class only)."""

    agent: str
    at: datetime
    reason_class: str


@dataclass(frozen=True)
class SkipLine:
    agent: str
    ticks: int
    reasons: list[str]  # classes, most frequent first

    @property
    def text(self) -> str:
        noun = "tick" if self.ticks == 1 else "ticks"
        return f"{self.agent} skipped {self.ticks} {noun}: {', '.join(self.reasons)}"


@dataclass(frozen=True)
class NightShift:
    since: datetime  # effective start, after clamping
    until: datetime
    clamped: bool
    shipped: list[Shipped] = field(default_factory=list)
    new_records: list[NewRecords] = field(default_factory=list)
    recovered: list[Recovery] = field(default_factory=list)
    failing: list[Failure] = field(default_factory=list)
    field_warnings: list[FieldWarning] = field(default_factory=list)
    exposure: list[FirstTouch] = field(default_factory=list)
    agent_skips: list[SkipLine] = field(default_factory=list)
    squeeze: Squeezer | None = None  # the top squeezer, only when it is new since `since`


def clamp_since(since: datetime, now: datetime) -> tuple[datetime, bool]:
    """`since` as UTC, no further back than 14 days. A `since` after `now` is an error."""
    if since.tzinfo is None:
        raise InvalidSince("since needs a timezone")
    if since > now:
        raise InvalidSince("since is in the future")
    floor = now - MAX_LOOKBACK
    return (floor, True) if since < floor else (since, False)


def is_housekeeping(kind: str) -> bool:
    return kind in HOUSEKEEPING_KINDS or kind.endswith(("_snapshot", "_sample"))


def failing_now(statuses: Sequence[SourceStatus]) -> list[Failure]:
    return [
        Failure(s.source, s.last_error, s.last_attempt)
        for s in statuses
        if s.last_error and s.source != RECOVERY_SOURCE
    ]


def skip_lines(skips: Sequence[AgentSkip], since: datetime, now: datetime) -> list[SkipLine]:
    by_agent: dict[str, Counter[str]] = {}
    for k in skips:
        if since < k.at <= now:
            by_agent.setdefault(k.agent, Counter())[k.reason_class] += 1
    return [
        SkipLine(a, sum(c.values()), [r for r, _ in sorted(c.items(), key=lambda x: (-x[1], x[0]))])
        for a, c in sorted(by_agent.items())
    ]


def build_night_shift(
    since: datetime,
    now: datetime,
    shipped: Sequence[Shipped],
    counts: Sequence[tuple[str, str, int]],
    recoveries: Sequence[Recovery],
    statuses: Sequence[SourceStatus],
    field_warnings: Sequence[FieldWarning] = (),
    first_touches: Sequence[FirstTouch] = (),
    agent_skips: Sequence[AgentSkip] = (),
    squeeze: Squeezer | None = None,
) -> NightShift:
    effective, clamped = clamp_since(since, now)
    failing = failing_now(statuses)
    still_failing = {f.page for f in failing}
    return NightShift(
        since=effective,
        until=now,
        clamped=clamped,
        shipped=sorted((s for s in shipped if effective < s.at <= now), key=lambda s: s.at)[
            :MAX_SHIPPED
        ],
        new_records=[NewRecords(s, k, n) for s, k, n in counts if n > 0 and not is_housekeeping(k)],
        recovered=sorted(
            (
                r
                for r in recoveries
                if effective < r.recovered_at <= now and r.page not in still_failing
            ),
            key=lambda r: r.recovered_at,
        ),
        failing=sorted(failing, key=lambda f: f.page),
        field_warnings=list(field_warnings),
        exposure=sorted(
            (t for t in first_touches if effective < t.at <= now), key=lambda t: (t.at, t.client)
        ),
        agent_skips=skip_lines(agent_skips, effective, now),
        squeeze=squeeze,
    )


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _when(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _shipped(repo: Repository, since: datetime) -> list[Shipped]:
    found: list[Shipped] = []
    for kind, label, time_key in ((PR_KIND, "pr", "merged_at"), (ISSUE_KIND, "issue", "closed_at")):
        for r in repo.list_records("github", kind, since=since):
            number, at = _int(r.payload.get("number")), _when(r.payload.get(time_key))
            if number is None or at is None:
                continue
            raw = r.payload.get("closes")
            closes = [n for n in (raw if isinstance(raw, list) else []) if _int(n) is not None]
            title = str(r.payload.get("title") or f"#{number}")
            found.append(Shipped("pr" if label == "pr" else "issue", number, title, at, closes))
    return found


def _recoveries(repo: Repository, since: datetime) -> list[Recovery]:
    found: list[Recovery] = []
    for r in repo.list_records(RECOVERY_SOURCE, RECOVERY_KIND, since=since):
        failed, back = _when(r.payload.get("failed_at")), _when(r.payload.get("recovered_at"))
        source = r.payload.get("source")
        if isinstance(source, str) and failed and back:
            found.append(Recovery(source, str(r.payload.get("error") or ""), failed, back))
    return found


def _skips(repo: Repository, since: datetime) -> list[AgentSkip]:
    found: list[AgentSkip] = []
    for r in repo.list_records("agent_runs", "agent_skip", since=since):
        agent, cls = r.payload.get("agent"), r.payload.get("reason_class")
        if isinstance(agent, str) and isinstance(cls, str):
            found.append(AgentSkip(agent, r.observed_at, cls))
    return found


def get_night_shift(
    repo: Repository, settings: Settings, clock: Clock, since: datetime
) -> NightShift:
    now = clock.now()
    effective, _ = clamp_since(since, now)
    return build_night_shift(
        since,
        now,
        _shipped(repo, effective),
        repo.count_records_by_kind(effective, now, exclude_sources=(RECOVERY_SOURCE,)),
        _recoveries(repo, effective),
        repo.list_statuses(),
        get_field_warnings(repo, settings, clock),
        [
            FirstTouch(p.token_name, p.tool, p.sensitivity, p.first_at)
            for p in repo.new_mcp_pairs(effective, now, SENSITIVE)
        ],
        _skips(repo, effective),
        new_squeezer(repo, settings, now, effective),
    )
