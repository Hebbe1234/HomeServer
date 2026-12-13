import pytest

from homeserver.contrarian import (
    Candidate,
    Cell,
    Floors,
    HistoryFilm,
    cell_years,
    score_candidates,
    unseen_regions,
)

ALL_GENRES = (28, 12, 16, 35, 80, 99, 18, 10751, 14, 36, 27, 10402, 9648, 10749, 878, 53, 10752, 37)


def _history() -> list[HistoryFilm]:
    # Plenty of post-1970 English/European films covering every genre, nothing older, no Asia/other.
    films = []
    for i in range(30):
        films.append(HistoryFilm(1975 + i % 6 * 10, ALL_GENRES, "en" if i % 2 else "da"))
    return films


def test_pre1970_and_non_us_eu_rank_first() -> None:
    cells = unseen_regions(_history())
    assert [(c.kind, c.key) for c in cells] == [
        ("decade", "pre1970"),
        ("region", "asia"),
        ("region", "other"),
    ]
    assert all(c.count == 0 for c in cells)


def test_few_logs_included_and_ordered_by_count() -> None:
    hist = [*_history(), HistoryFilm(1950, (), "ja")]
    cells = unseen_regions(hist)
    assert [(c.kind, c.key, c.count) for c in cells] == [
        ("region", "other", 0),
        ("decade", "pre1970", 1),
        ("region", "asia", 1),
    ]


def test_max_count_zero_and_empty_history() -> None:
    hist = [*_history(), HistoryFilm(1950, (), "ja")]
    assert [c.key for c in unseen_regions(hist, max_count=0)] == ["other"]


def _c(i: int, **kw: object) -> Candidate:
    base: dict[str, object] = {
        "tmdb_id": i,
        "title": f"Film {i}",
        "year": 1960,
        "genre_ids": (18,),
        "original_language": "en",
        "vote_average": 8.0,
        "vote_count": 1000,
        "runtime": 100,
    }
    base.update(kw)
    return Candidate(**base)  # type: ignore[arg-type]


PRE = Cell("decade", "pre1970", 0)
ASIA = Cell("region", "asia", 0)


def test_picks_from_first_cell_and_names_it() -> None:
    pick = score_candidates([PRE, ASIA], [_c(1, year=1999, original_language="ja"), _c(2)])
    assert pick is not None
    assert pick.candidate.tmdb_id == 2
    assert pick.cell == PRE
    assert pick.reason.startswith("Du har aldrig set noget fra før 1970")
    assert "Film 2" in pick.reason


def test_falls_through_to_next_cell() -> None:
    pick = score_candidates([PRE, ASIA], [_c(1, year=1999, original_language="ja")])
    assert pick is not None and pick.cell == ASIA
    assert "asiatiske" in pick.reason


@pytest.mark.parametrize(
    "kw",
    [
        {"vote_average": 7.1},
        {"vote_count": 499},
        {"runtime": 111},
    ],
)
def test_floors_exclude(kw: dict[str, object]) -> None:
    assert score_candidates([PRE], [_c(1, **kw)]) is None


def test_floor_boundaries_pass() -> None:
    assert score_candidates([PRE], [_c(1, vote_average=7.2, vote_count=500, runtime=110)])


def test_unknown_runtime_allowed_seen_excluded() -> None:
    assert score_candidates([PRE], [_c(1, runtime=None)]) is not None
    assert score_candidates([PRE], [_c(1)], Floors(excluded_ids=frozenset({1}))) is None


def test_ties_by_rating_then_lowest_tmdb_id() -> None:
    pick = score_candidates([PRE], [_c(9), _c(3), _c(5, vote_average=8.5)])
    assert pick is not None and pick.candidate.tmdb_id == 5
    pick = score_candidates([PRE], [_c(9), _c(3), _c(7)])
    assert pick is not None and pick.candidate.tmdb_id == 3


def test_genre_cell_and_no_cells() -> None:
    g = Cell("genre", "878", 1)
    pick = score_candidates([g], [_c(1, genre_ids=(878, 18))])
    assert pick is not None and "science fiction" in pick.reason
    assert "næsten aldrig" in pick.reason
    assert score_candidates([], [_c(1)]) is None


def test_cell_years() -> None:
    assert cell_years(PRE) == (None, 1969)
    assert cell_years(Cell("decade", "1980", 0)) == (1980, 1989)
    assert cell_years(ASIA) == (None, None)
