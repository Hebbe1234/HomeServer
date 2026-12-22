"""Backlog map rules: what kind of issue it is, what became of it, and a one-line gist.

Pure functions plus the plain issue record the nightly sync works on (see backlog_job).
"""

import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import text

from homeserver.store.repo import Repository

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


# Minimum similarity (0-1) for a hit. Similarity is `ts_rank_cd / (ts_rank_cd + 1)`, so one
# matching term in a short title+gist lands around 0.1 and two or more well above 0.2.
MIN_SIMILARITY = 0.05

_SEARCH_SQL = text(
    """
WITH q AS (
  SELECT replace(websearch_to_tsquery('danish', immutable_unaccent(:q))::text, '&', '|')::tsquery
         AS ts
), hits AS (
  SELECT b.number, b.title, b.kind, b.state, b.gist, b.closed_at,
         ts_rank_cd(b.tsv, q.ts) AS rank
  FROM backlog_index b, q
  WHERE b.tsv @@ q.ts
)
SELECT number, title, kind, state, gist, closed_at, rank / (rank + 1) AS similarity
FROM hits
WHERE rank / (rank + 1) >= :min_similarity
ORDER BY similarity DESC, number DESC
LIMIT :limit
"""
)


@dataclass(frozen=True)
class BacklogHit:
    number: int
    title: str
    kind: str
    fate: str
    gist: str
    similarity: float
    warning: str | None


def fate_text(state: str, closed_at: datetime | None) -> str:
    """ "open", "rejected 2026-12-02" or "built" (no PR link is stored in the index)."""
    if state == "rejected" and closed_at is not None:
        return f"rejected {closed_at.date().isoformat()}"
    return state


def backlog_search_out(repo: Repository, q: str, limit: int = 5) -> dict[str, Any]:
    """The shared payload of GET /admin/backlog/search and the `search_backlog` MCP tool."""
    return {"hits": [asdict(h) for h in search_backlog(repo, q, limit)]}


def search_backlog(repo: Repository, q: str, limit: int = 5) -> list[BacklogHit]:
    """Ideas, epics and tasks matching `q`, best first, at most `limit` (1-50).

    Full-text (Danish, unaccented, websearch syntax) over title and gist. Terms are OR-ed so a
    reworded duplicate still matches on its shared words; `ts_rank_cd` ranks it, and similarity
    is that rank normalised to 0-1 (`r / (r + 1)`). Hits under `MIN_SIMILARITY` are dropped, so
    an unrelated query gives an empty list. Rejected hits carry a `warning`.
    """
    if not q.strip():
        return []
    rows = repo.session.execute(
        _SEARCH_SQL,
        {"q": q, "min_similarity": MIN_SIMILARITY, "limit": max(1, min(limit, 50))},
    ).all()
    return [
        BacklogHit(
            number=r.number,
            title=r.title,
            kind=r.kind,
            fate=fate_text(r.state, r.closed_at),
            gist=r.gist,
            similarity=round(float(r.similarity), 3),
            warning=(
                f"Rejected before ({fate_text(r.state, r.closed_at)}): check #{r.number} "
                "for why before proposing it again."
                if r.state == "rejected"
                else None
            ),
        )
        for r in rows
    ]
