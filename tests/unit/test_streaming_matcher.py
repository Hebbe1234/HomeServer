from datetime import date

import pytest

from homeserver.sources.letterboxd.import_csv import WatchlistEntry
from homeserver.sources.streaming.client import TmdbMovie
from homeserver.sources.streaming.matcher import Unmatched, match_watchlist

D = date(2026, 1, 1)


def entry(title: str, year: int | None) -> WatchlistEntry:
    return WatchlistEntry(title=title, year=year, added=D, uri=f"https://boxd.it/{title}")


MATRIX = TmdbMovie(603, "The Matrix", 1999)
CASES = [
    (
        "exact",
        entry("The Matrix", 1999),
        [MATRIX, TmdbMovie(604, "The Matrix Reloaded", 2003)],
        603,
        None,
    ),
    ("case and spacing", entry("the  matrix", 1999), [MATRIX], 603, None),
    ("wrong year", entry("The Matrix", 2000), [MATRIX], None, "no_match"),
    ("no results", entry("Nope", 2001), [], None, "no_match"),
    ("no year", entry("The Matrix", None), [MATRIX], None, "no_year"),
    (
        "ambiguous",
        entry("Dune", 1984),
        [TmdbMovie(1, "Dune", 1984), TmdbMovie(2, "Dune", 1984)],
        None,
        "ambiguous",
    ),
    (
        "ambiguous duplicate id ok",
        entry("Dune", 1984),
        [TmdbMovie(1, "Dune", 1984), TmdbMovie(1, "Dune", 1984)],
        1,
        None,
    ),
    (
        "one dominant film among namesakes",
        entry("Taxi Driver", 1976),
        [TmdbMovie(103, "Taxi Driver", 1976, 14222), TmdbMovie(2, "Taxi Driver", 1976, 5)],
        103,
        None,
    ),
    (
        "no dominant film",
        entry("Dune", 1984),
        [TmdbMovie(1, "Dune", 1984, 90), TmdbMovie(2, "Dune", 1984, 40)],
        None,
        "ambiguous",
    ),
    (
        "release a year after the festival year",
        entry("Palo Alto", 2013),
        [TmdbMovie(192132, "Palo Alto", 2014, 945), TmdbMovie(3, "Palo alto", 2024, 0)],
        192132,
        None,
    ),
    (
        "a year off and obscure",
        entry("Medea", 1988),
        [TmdbMovie(4, "Medea", 1989, 2)],
        None,
        "no_match",
    ),
    (
        "two years off",
        entry("Medea", 1988),
        [TmdbMovie(5, "Medea", 1990, 500)],
        None,
        "no_match",
    ),
    (
        "exact year wins over a bigger neighbour",
        entry("Medea", 1988),
        [TmdbMovie(6, "Medea", 1988, 0), TmdbMovie(7, "Medea", 1989, 500)],
        6,
        None,
    ),
]


@pytest.mark.parametrize(
    ("name", "e", "results", "tmdb", "reason"), CASES, ids=[c[0] for c in CASES]
)
async def test_matching(
    name: str, e: WatchlistEntry, results: list[TmdbMovie], tmdb: int | None, reason: str | None
) -> None:
    async def search(title: str) -> list[TmdbMovie]:
        return results

    out = await match_watchlist([e], search)
    if tmdb is not None:
        assert out.matched == {e.uri: tmdb}
        assert out.unmatched == []
    else:
        assert out.matched == {}
        assert out.unmatched == [Unmatched(e, reason or "")]
