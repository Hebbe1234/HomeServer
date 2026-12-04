"""Match Letterboxd watchlist entries to TMDB ids; non-unique hits are listed unmatched."""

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


def _norm(title: str) -> str:
    return " ".join(title.casefold().split())


async def match_watchlist(
    entries: Iterable[WatchlistEntry],
    search: Callable[[str], Awaitable[list[TmdbMovie]]],
) -> MatchResult:
    """Exact normalised title and year; one distinct tmdb id resolves, several are ambiguous."""
    result = MatchResult()
    for entry in entries:
        if entry.year is None:
            result.unmatched.append(Unmatched(entry, "no_year"))
            continue
        ids = {
            m.tmdb_id
            for m in await search(entry.title)
            if m.year == entry.year and _norm(m.title) == _norm(entry.title)
        }
        if len(ids) == 1:
            result.matched[entry.uri] = ids.pop()
        else:
            result.unmatched.append(Unmatched(entry, "ambiguous" if ids else "no_match"))
    return result
