"""Shelf trim: a keep score per film or series, and the few titles worth removing first.

Pure: no database, no clock. The caller joins the sources into `ShelfTitle` rows (see
`queries.get_shelf_trim`). Nothing here removes anything; it only proposes.

Keep score, 0-100, higher means keep. It starts at 50 and adds or subtracts:
last play (within 30 days +35, within 180 days +20, over a year ago -10, known but never played
-15; unknown play state adds nothing), Letterboxd rating (4+ stars +30, 3 to 3.5 +5, 2 or less
-15), on the watchlist +20, Duel rank (top 10 +20, otherwise +10), unfinished (stopped between
10 and 90 percent: +15 when played within 60 days, since you may resume, -20 when the last play
is over 180 days ago, an abandoned start) and added within 60 days +20. Size only breaks ties:
it lowers the unrounded sort key by under one point.

Inputs that have no source in the hub yet (play progress, Duel rankings) are plain optional fields
that default to "unknown" and then add nothing.
"""

from dataclasses import dataclass, field
from datetime import datetime

GB = 1024**3
MAX_CANDIDATES = 10
KEEP_ABOVE = 60  # a score at or above this is never proposed

_RECENT_PLAY = 30
_MID_PLAY = 180
_OLD_PLAY = 365
_RECENTLY_ADDED = 60
_RESUME_WINDOW = 60
_UNFINISHED = (0.10, 0.90)


@dataclass(frozen=True)
class ShelfTitle:
    key: str  # arr inventory id, e.g. "radarr:12"
    title: str
    service: str  # radarr or sonarr
    size_bytes: int
    added: datetime | None
    last_played: datetime | None
    played: bool | None  # None: Jellyfin does not know the title
    tags: frozenset[int] = frozenset()
    progress: float | None = None  # 0..1 of the last started play, when known
    rating: float | None = None  # Letterboxd stars, 0.5 to 5
    on_watchlist: bool = False
    duel_rank: int | None = None  # 1 is the best; None when not in a Duel ranking


@dataclass(frozen=True)
class Verdict:
    score: int
    raw: float  # score before rounding, minus the size tiebreak; sort on this
    reason: str
    protected: bool = False


@dataclass(frozen=True)
class Candidate:
    key: str
    title: str
    service: str
    size_bytes: int
    score: int
    reason: str


@dataclass(frozen=True)
class ShelfTrim:
    candidates: list[Candidate] = field(default_factory=list)
    freed_bytes: int = 0

    @property
    def freed_gb(self) -> float:
        return round(self.freed_bytes / GB, 1)


def _days(now: datetime, then: datetime) -> int:
    return max(0, (now - then).days)


def keep_score(
    t: ShelfTitle, now: datetime, protected_tags: frozenset[int] = frozenset()
) -> Verdict:
    """Score one title and explain it in one line. A protected tag short-circuits the score."""
    if t.tags & protected_tags:
        return Verdict(100, 100.0, "protected by tag", protected=True)
    score = 50.0
    notes: list[str] = []
    played_days: int | None = None
    if t.last_played is not None:
        played_days = _days(now, t.last_played)
        if played_days <= _RECENT_PLAY:
            score += 35
        elif played_days <= _MID_PLAY:
            score += 20
        elif played_days > _OLD_PLAY:
            score -= 10
        notes.append("played today" if played_days == 0 else f"played {played_days} days ago")
    elif t.played is False:
        score -= 15
        notes.append("never played")
    if t.rating is not None:
        if t.rating >= 4:
            score += 30
        elif t.rating >= 3:
            score += 5
        else:
            score -= 15
        notes.append(f"rated {t.rating:g}")
    if t.on_watchlist:
        score += 20
        notes.append("on your watchlist")
    if t.duel_rank is not None:
        score += 20 if t.duel_rank <= 10 else 10
        notes.append(f"Duel rank {t.duel_rank}")
    if (
        t.progress is not None
        and _UNFINISHED[0] <= t.progress <= _UNFINISHED[1]
        and played_days is not None
    ):
        if played_days <= _RESUME_WINDOW:
            score += 15
            notes.append(f"stopped at {t.progress:.0%}")
        elif played_days > _MID_PLAY:
            score -= 20
            notes.append(f"abandoned at {t.progress:.0%}")
    if t.added is not None and _days(now, t.added) < _RECENTLY_ADDED:
        score += 20
        notes.append(f"added {_days(now, t.added)} days ago")
    clamped = min(100.0, max(0.0, score))
    tiebreak = min(t.size_bytes / GB / 100, 0.99)
    notes.append(f"{t.size_bytes / GB:.1f} GB")
    return Verdict(round(clamped), clamped - tiebreak, ", ".join(notes))


def shelf_trim(
    titles: list[ShelfTitle],
    now: datetime,
    protected_tags: frozenset[int] = frozenset(),
    limit: int = MAX_CANDIDATES,
) -> ShelfTrim:
    """The lowest-scoring titles (score under KEEP_ABOVE, protected ones excluded), at most `limit`.

    Ties go to the bigger title, then the key. `freed_bytes` is what removing all of them frees.
    """
    scored = [(t, keep_score(t, now, protected_tags)) for t in titles]
    open_ = [(t, v) for t, v in scored if not v.protected and v.score < KEEP_ABOVE]
    open_.sort(key=lambda tv: (tv[1].raw, tv[0].key))
    picked = [
        Candidate(t.key, t.title, t.service, t.size_bytes, v.score, v.reason)
        for t, v in open_[:limit]
    ]
    return ShelfTrim(picked, sum(c.size_bytes for c in picked))
