"""Backlog map rules: what kind of issue it is, what became of it, and a one-line gist.

Pure functions plus the plain issue record the nightly sync works on (see backlog_job).
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

Kind = Literal["idea", "epic", "task"]
Fate = Literal["open", "built", "rejected"]

GIST_LIMIT = 200
_HEADING = re.compile(r"^\s*#{1,6}\s")
_PART_OF = re.compile(r"^\s*part of\s+#(\d+)", re.IGNORECASE | re.MULTILINE)


@dataclass(frozen=True)
class BacklogIssue:
    number: int
    title: str
    body: str
    labels: tuple[str, ...]
    state: str
    state_reason: str | None
    closed_at: datetime | None
    updated_at: datetime


def kind_of(labels: Iterable[str], title: str) -> Kind:
    """`epic` label (or an "Epic:" title) wins over `idea`; everything else is a task."""
    names = {x.lower() for x in labels}
    if "epic" in names or title.strip().lower().startswith("epic:"):
        return "epic"
    return "idea" if "idea" in names else "task"


def fate_of(state: str, state_reason: str | None) -> Fate:
    """Open stays open; closed as not planned is rejected; any other close counts as built."""
    if state != "closed":
        return "open"
    return "rejected" if state_reason == "not_planned" else "built"


def gist_of(body: str | None) -> str:
    """The first meaningful body line (no headings or "Part of #N" lines), at most 200 chars."""
    for line in (body or "").splitlines():
        text = " ".join(line.split())
        if not text or _HEADING.match(line) or _PART_OF.match(line):
            continue
        return text if len(text) <= GIST_LIMIT else text[: GIST_LIMIT - 1].rstrip() + "…"
    return ""


def parent_of(body: str | None) -> int | None:
    """The epic number from a "Part of #N" line, if any."""
    m = _PART_OF.search(body or "")
    return int(m.group(1)) if m else None
