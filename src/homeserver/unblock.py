"""Unblock desk: rank the owner's `needs-human` issues by what they switch on per minute.

Pure functions only. The GitHub reads live in `sources/github/admin.py`; issue bodies are used
for the estimate and the dependency links and are never stored.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from homeserver.pencil import Interval, free_between

Kind = Literal["decision", "task"]

MINUTES_PER_STEP = 5
MIN_MINUTES = 5
MAX_MINUTES = 60
PARKED_LABEL = "parked"
NEEDS_HUMAN_LABEL = "needs-human"
SHOWN_UNLOCKS = 3

_STEP_RE = re.compile(r"^\s*(?:[-*]\s+\[[ xX]\]|\d+[.)])\s+\S", re.MULTILINE)
_DEPENDS_RE = re.compile(r"depends\s+on\b([^\n]*)", re.IGNORECASE)
_PART_OF_RE = re.compile(r"part\s+of\s+#(\d+)", re.IGNORECASE)
_NUMBER_RE = re.compile(r"#(\d+)")
_DECISION_RE = re.compile(r"^\s*(?:human:\s*)?decide\b", re.IGNORECASE)


@dataclass(frozen=True)
class OpenIssue:
    """An open (non-PR) issue as far as the desk needs it."""

    number: int
    title: str
    body: str
    labels: tuple[str, ...]
    created_at: datetime | None = None

    @property
    def needs_human(self) -> bool:
        return NEEDS_HUMAN_LABEL in self.labels


@dataclass(frozen=True)
class UnblockItem:
    number: int
    title: str
    age_days: int
    minutes: int
    kind: Kind
    unlocks: tuple[str, ...]


def estimate_minutes(body: str) -> int:
    """Five minutes per checklist or numbered step, clamped to 5-60."""
    steps = len(_STEP_RE.findall(body or ""))
    return max(MIN_MINUTES, min(MAX_MINUTES, steps * MINUTES_PER_STEP))


def classify(title: str, body: str = "") -> Kind:
    """A yes/no item ("Human: decide ...") is a decision, everything else a task."""
    return "decision" if _DECISION_RE.match(title) else "task"


def _depends_on(issue: OpenIssue) -> set[int]:
    return {int(n) for line in _DEPENDS_RE.findall(issue.body) for n in _NUMBER_RE.findall(line)}


def _parent(issue: OpenIssue) -> int | None:
    m = _PART_OF_RE.search(issue.body)
    return int(m.group(1)) if m else None


def unlocks(issue: OpenIssue, all_open: list[OpenIssue]) -> list[str]:
    """Titles of open issues that depend on `issue`, or siblings under its parent that the
    agents can pick up (not `needs-human`). Ordered by issue number, without duplicates."""
    parent = _parent(issue)
    found: dict[int, str] = {}
    for other in all_open:
        if other.number == issue.number:
            continue
        depends = issue.number in _depends_on(other)
        sibling = parent is not None and _parent(other) == parent and not other.needs_human
        if depends or sibling:
            found[other.number] = other.title
    return [found[n] for n in sorted(found)]


def build_items(
    needs_human: list[OpenIssue], all_open: list[OpenIssue], now: datetime
) -> list[UnblockItem]:
    """One item per open `needs-human` issue the owner has not parked."""
    items: list[UnblockItem] = []
    for issue in needs_human:
        if PARKED_LABEL in issue.labels:
            continue
        age = max(0, (now - issue.created_at).days) if issue.created_at else 0
        items.append(
            UnblockItem(
                number=issue.number,
                title=issue.title,
                age_days=age,
                minutes=estimate_minutes(issue.body),
                kind=classify(issue.title, issue.body),
                unlocks=tuple(unlocks(issue, all_open)),
            )
        )
    return items


def rank(items: list[UnblockItem], limit: int = 3) -> list[UnblockItem]:
    """Most unlocked per minute first; older first, decisions before tasks on equal score."""

    def key(i: UnblockItem) -> tuple[float, int, int, int]:
        return (
            -len(i.unlocks) / i.minutes,
            0 if i.kind == "decision" else 1,
            -i.age_days,
            i.number,
        )

    return sorted(items, key=key)[: max(0, limit)]


def _join(names: list[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"


def total_line(items: list[UnblockItem]) -> str:
    """ "3 things, about 25 minutes, would switch on X, Y and Z"; a plain line for none."""
    if not items:
        return "Nothing is waiting on you."
    things = f"{len(items)} thing{'' if len(items) == 1 else 's'}"
    line = f"{things}, about {sum(i.minutes for i in items)} minutes"
    names: list[str] = []
    for item in items:
        names += [u for u in item.unlocks if u not in names]
    if not names:
        return line
    shown = names[:SHOWN_UNLOCKS]
    more = len(names) - len(shown)
    tail = _join(shown) if not more else f"{', '.join(shown)} and {more} more"
    return f"{line}, would switch on {tail}"


# ---- tinker hour: a read-only suggestion for when to do the top items ----------------------

MIN_BLOCK_MINUTES = 20
MAX_BLOCK_MINUTES = 30
GAP_DAYS = 7
BUFFER_MINUTES = 10
EVENING = (time(19), time(21))
WORKDAY = (time(9), time(17))
LUNCH = (time(12), time(13))
STEP_MINUTES = 5


@dataclass(frozen=True)
class TinkerBlock:
    start: datetime
    end: datetime
    numbers: tuple[int, ...]


def tinker_gaps(
    busy: Sequence[Interval], now: datetime, tz: ZoneInfo, days: int = GAP_DAYS
) -> list[Interval]:
    """Free time over the next `days` days: every evening 19:00-21:00 and weekday work hours
    minus lunch, each event padded by a buffer. Read-only; nothing is written anywhere."""
    local_now = now.astimezone(tz)
    buf = timedelta(minutes=BUFFER_MINUTES)
    blocked = [(s.astimezone(tz) - buf, e.astimezone(tz) + buf) for s, e in busy]
    out: list[Interval] = []
    for offset in range(days):
        day = local_now.date() + timedelta(days=offset)
        windows = [(datetime.combine(day, EVENING[0], tz), datetime.combine(day, EVENING[1], tz))]
        day_blocked = list(blocked)
        if day.weekday() < 5:
            windows.append(
                (datetime.combine(day, WORKDAY[0], tz), datetime.combine(day, WORKDAY[1], tz))
            )
            day_blocked.append(
                (datetime.combine(day, LUNCH[0], tz), datetime.combine(day, LUNCH[1], tz))
            )
        for start, end in windows:
            out.extend(free_between((max(start, local_now), end), day_blocked))
    return sorted(out)


def _in_quiet(moment: datetime, quiet: tuple[int, int]) -> bool:
    start, end = quiet
    hour = moment.hour
    return (hour >= start or hour < end) if start > end else (start <= hour < end)


def _round_up(moment: datetime) -> datetime:
    base = moment.replace(second=0, microsecond=0)
    if base < moment:
        base += timedelta(minutes=1)
    return base + timedelta(minutes=(-base.minute) % STEP_MINUTES)


def pick_gap(
    items: Sequence[UnblockItem],
    gaps: Sequence[Interval],
    tz: ZoneInfo,
    quiet: tuple[int, int] = (22, 7),
) -> TinkerBlock | None:
    """The best free 20-30 minute slot: the earliest evening one (fully inside 19:00-21:00),
    else the earliest slot at all. Never starts or ends inside the quiet hours."""
    if not items:
        return None
    length = timedelta(minutes=min(MAX_BLOCK_MINUTES, max(MIN_BLOCK_MINUTES, items[0].minutes)))
    best: tuple[tuple[int, datetime], Interval] | None = None
    for gap_start, gap_end in gaps:
        start = _round_up(gap_start.astimezone(tz))
        while start + length <= gap_end:
            end = start + length
            if not (_in_quiet(start, quiet) or _in_quiet(end - timedelta(minutes=1), quiet)):
                local_end = end.astimezone(tz)
                evening = (
                    start.time() >= EVENING[0]
                    and local_end.date() == start.date()
                    and local_end.time() <= EVENING[1]
                )
                key = (0 if evening else 1, start)
                if best is None or key < best[0]:
                    best = (key, (start, end))
                break  # later starts in this gap cannot beat its first valid one
            start += timedelta(minutes=STEP_MINUTES)
    if best is None:
        return None
    start, end = best[1]
    return TinkerBlock(start, end, tuple(i.number for i in items))
