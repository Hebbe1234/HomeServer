"""Match Letterboxd watchlist entries to TMDB ids; unclear hits are listed unmatched."""

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field

from homeserver.sources.letterboxd.import_csv import WatchlistEntry
from homeserver.sources.streaming.client import TmdbMovie


@dataclass(frozen=True)
class Unmatched:
    entry: WatchlistEntry
    reason: str  # no_year | no_match | ambiguous


@dataclass
class MatchResult:
    matched: dict[str, int] = field(default_factory=dict)  # Letterboxd URI -> tmdb_id
    unmatched: list[Unmatched] = field(default_factory=list)


# Votes a film needs to stand out from its namesakes, and by how much it must beat the next one.
MIN_VOTES = 10
DOMINANCE = 10


def _norm(title: str) -> str:
    return " ".join(title.casefold().split())


def _dominant(votes: dict[int, int]) -> int | None:
    """The one film nearly all the votes are on, if there is one."""
    best, second = [*sorted(votes, key=votes.__getitem__, reverse=True), None, None][:2]
    if best is None or votes[best] < MIN_VOTES:
        return None
    if second is not None and votes[best] < DOMINANCE * votes[second]:
        return None
    return best


async def match_watchlist(
    entries: Iterable[WatchlistEntry],
    search: Callable[[str], Awaitable[list[TmdbMovie]]],
) -> MatchResult:
    """Exact normalised title. A single film of that year resolves, as does a dominant one among
    several. With none that year, a dominant film one year off resolves (Letterboxd often has the
    festival year, TMDB the release year)."""
    result = MatchResult()
    for entry in entries:
        if entry.year is None:
            result.unmatched.append(Unmatched(entry, "no_year"))
            continue
        named = [m for m in await search(entry.title) if _norm(m.title) == _norm(entry.title)]
        same = {m.tmdb_id: m.vote_count for m in named if m.year == entry.year}
        if len(same) == 1:
            found: int | None = next(iter(same))
        elif same:
            found = _dominant(same)
        else:
            near = (entry.year - 1, entry.year + 1)
            found = _dominant({m.tmdb_id: m.vote_count for m in named if m.year in near})
        if found is not None:
            result.matched[entry.uri] = found
        else:
            result.unmatched.append(Unmatched(entry, "ambiguous" if same else "no_match"))
    return result
