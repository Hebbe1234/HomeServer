"""Contrarian pick: find the genre/decade/region cells the owner never watches and choose one
well-rated, short film from them. Pure functions; no I/O."""

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

GENRES: dict[int, str] = {
    28: "action",
    12: "eventyr",
    16: "animation",
    35: "komedie",
    80: "krimi",
    99: "dokumentar",
    18: "drama",
    10751: "familie",
    14: "fantasy",
    36: "historie",
    27: "gyser",
    10402: "musik",
    9648: "mysterie",
    10749: "romantik",
    878: "science fiction",
    53: "thriller",
    10752: "krig",
    37: "western",
}
PRE_1970 = "pre1970"
DECADES: tuple[int, ...] = (1970, 1980, 1990, 2000, 2010, 2020)
REGION_LABELS: dict[str, str] = {
    "en": "engelsksprogede",
    "europe": "europæiske",
    "asia": "asiatiske",
    "other": "latinamerikanske, afrikanske og mellemøstlige",
}
EUROPE = frozenset(
    {
        "da",
        "sv",
        "no",
        "nb",
        "nn",
        "fi",
        "is",
        "de",
        "nl",
        "fr",
        "es",
        "it",
        "pt",
        "pl",
        "cs",
        "sk",
        "hu",
        "ro",
        "bg",
        "el",
        "hr",
        "sr",
        "sl",
        "uk",
        "ru",
        "et",
        "lv",
        "lt",
        "ca",
    }
)
ASIA = frozenset(
    {"ja", "ko", "zh", "cn", "hi", "ta", "te", "ml", "bn", "th", "vi", "id", "ms", "tl", "fa", "ur"}
)
REGION_LANGUAGES: dict[str, tuple[str, ...]] = {
    "en": ("en",),
    "europe": tuple(sorted(EUROPE)),
    "asia": tuple(sorted(ASIA)),
}


@dataclass(frozen=True)
class HistoryFilm:
    year: int | None
    genre_ids: tuple[int, ...] = ()
    original_language: str | None = None


@dataclass(frozen=True)
class Cell:
    kind: str  # "decade" | "region" | "genre"
    key: str
    count: int

    @property
    def label(self) -> str:
        return cell_label(self.kind, self.key)


@dataclass(frozen=True)
class Candidate:
    tmdb_id: int
    title: str
    year: int | None
    genre_ids: tuple[int, ...]
    original_language: str
    vote_average: float
    vote_count: int
    poster_path: str | None = None
    runtime: int | None = None  # discover does not return it; None = already filtered upstream


@dataclass(frozen=True)
class Floors:
    min_vote_average: float = 7.2
    min_votes: int = 500
    max_runtime: int = 110
    excluded_ids: frozenset[int] = field(default_factory=frozenset)  # logged or on the watchlist


@dataclass(frozen=True)
class Pick:
    candidate: Candidate
    cell: Cell
    reason: str


def decade_key(year: int) -> str:
    return PRE_1970 if year < 1970 else str(year // 10 * 10)


def region_key(language: str) -> str:
    if language == "en":
        return "en"
    if language in EUROPE:
        return "europe"
    if language in ASIA:
        return "asia"
    return "other"


def cell_label(kind: str, key: str) -> str:
    if kind == "decade":
        return "før 1970" if key == PRE_1970 else f"{key}'erne"
    if kind == "region":
        return REGION_LABELS[key]
    return GENRES[int(key)]


def cell_years(cell: Cell) -> tuple[int | None, int | None]:
    """Year range for a decade cell (None, None for other kinds)."""
    if cell.kind != "decade":
        return (None, None)
    if cell.key == PRE_1970:
        return (None, 1969)
    return (int(cell.key), int(cell.key) + 9)


_KIND_ORDER = {"decade": 0, "region": 1, "genre": 2}


def unseen_regions(history: Iterable[HistoryFilm], max_count: int = 2) -> list[Cell]:
    """Cells with at most `max_count` logs, fewest first; ties by kind (decade, region, genre)
    then key, so the ranking is deterministic."""
    films = list(history)
    decades: Counter[str] = Counter(decade_key(f.year) for f in films if f.year is not None)
    regions: Counter[str] = Counter(
        region_key(f.original_language) for f in films if f.original_language
    )
    genres: Counter[int] = Counter(g for f in films for g in set(f.genre_ids))
    cells = [Cell("decade", k, decades[k]) for k in (PRE_1970, *(str(d) for d in DECADES))]
    cells += [Cell("region", k, regions[k]) for k in REGION_LABELS]
    cells += [Cell("genre", str(g), genres[g]) for g in GENRES]
    ranked = [c for c in cells if c.count <= max_count]
    return sorted(ranked, key=lambda c: (c.count, _KIND_ORDER[c.kind], c.key))


def _in_cell(cell: Cell, c: Candidate) -> bool:
    if cell.kind == "decade":
        return c.year is not None and decade_key(c.year) == cell.key
    if cell.kind == "region":
        return region_key(c.original_language) == cell.key
    return int(cell.key) in c.genre_ids


def _eligible(c: Candidate, floors: Floors) -> bool:
    return (
        c.tmdb_id not in floors.excluded_ids
        and c.vote_average >= floors.min_vote_average
        and c.vote_count >= floors.min_votes
        and (c.runtime is None or c.runtime <= floors.max_runtime)
    )


def reason_for(cell: Cell, c: Candidate, floors: Floors) -> str:
    runtime = f", under {floors.max_runtime} minutter" if c.runtime is not None else ""
    if cell.kind == "decade":
        lead = (
            "Du har aldrig set noget fra før 1970"
            if cell.count == 0 and cell.key == PRE_1970
            else f"Du har næsten ikke set noget fra {cell.label}"
            if cell.count
            else f"Du har aldrig set noget fra {cell.label}"
        )
    elif cell.kind == "region":
        lead = (
            f"Du har aldrig set en film fra de {cell.label} lande"
            if cell.count == 0
            else f"Du har næsten aldrig set en film fra de {cell.label} lande"
        )
    else:
        lead = (
            f"Du har aldrig set en film i genren {cell.label}"
            if cell.count == 0
            else f"Du har næsten aldrig set en film i genren {cell.label}"
        )
    return f"{lead}. {c.title} ({c.year or '?'}) er vurderet {c.vote_average:.1f}{runtime}."


def score_candidates(
    cells: Sequence[Cell], candidates: Iterable[Candidate], floors: Floors | None = None
) -> Pick | None:
    """First cell (in rank order) with an eligible candidate; within it the best rated, ties by
    lowest TMDB id. None when nothing passes the floors."""
    fl = floors or Floors()
    eligible = [c for c in candidates if _eligible(c, fl)]
    for cell in cells:
        matches = [c for c in eligible if _in_cell(cell, c)]
        if matches:
            best = min(matches, key=lambda c: (-c.vote_average, c.tmdb_id))
            return Pick(best, cell, reason_for(cell, best, fl))
    return None
