"""Unblock desk: rank the owner's `needs-human` issues by what they switch on per minute.

Pure functions only. The GitHub reads live in `sources/github/admin.py`; issue bodies are used
for the estimate and the dependency links and are never stored.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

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
