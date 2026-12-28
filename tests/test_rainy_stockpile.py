from datetime import UTC, date, datetime, timedelta

from homeserver.fresh_air import ForecastHour
from homeserver.rainy_stockpile import (
    WatchlistFilm,
    build_offer,
    indoor_score,
    pick_candidates,
    weekend_order,
)

SAT = date(2026, 12, 19)
SUN = date(2026, 12, 20)


def _day(d: date, temp: float, precip: float) -> list[ForecastHour]:
    start = datetime(d.year, d.month, d.day, tzinfo=UTC)
    return [ForecastHour(start + timedelta(hours=h), temp, precip, 10.0) for h in range(24)]


def _weekend(sat: tuple[float, float], sun: tuple[float, float]) -> list[ForecastHour]:
    return _day(SAT, *sat) + _day(SUN, *sun)


DRY = _weekend((8.0, 0.0), (8.0, 0.0))
WET_SAT = _weekend((8.0, 0.5), (8.0, 0.0))
COLD_SUN = _weekend((8.0, 0.0), (-4.0, 0.0))


def test_dry_weekend_scores_zero() -> None:
    s = indoor_score(DRY, [SAT, SUN], "UTC")
    assert s.indoor_days == 0 and not s.is_indoor_weekend


def test_wet_saturday() -> None:
    s = indoor_score(WET_SAT, [SAT, SUN], "UTC")
    assert s.indoor_days == 1 and s.wet_days == [SAT] and s.is_indoor_weekend


def test_cold_sunday() -> None:
    s = indoor_score(COLD_SUN, [SAT, SUN], "UTC")
    assert s.cold_days == [SUN] and s.is_indoor_weekend


def test_no_free_evenings_means_no_indoor_weekend() -> None:
    s = indoor_score(WET_SAT, [], "UTC")
    assert s.indoor_days == 1 and not s.is_indoor_weekend


def test_weekdays_ignored() -> None:
    mon = _day(date(2026, 12, 21), 8.0, 2.0)
    assert indoor_score(DRY + mon, [SAT], "UTC").indoor_days == 0


def _films() -> list[WatchlistFilm]:
    return [
        WatchlistFilm(1, "A", 4.0),
        WatchlistFilm(2, "B", 4.0),
        WatchlistFilm(3, "C", 4.0),
        WatchlistFilm(4, "D", 4.0),
        WatchlistFilm(5, "E", 4.0),
    ]


def test_film_cap() -> None:
    got = pick_candidates(_films(), set(), set(), 500.0, cap_films=3, cap_gb=100)
    assert [f.tmdb_id for f in got] == [1, 2, 3]


def test_size_cap_skips_too_big_but_continues() -> None:
    films = [WatchlistFilm(1, "A", 10.0), WatchlistFilm(2, "B", 9.0), WatchlistFilm(3, "C", 4.0)]
    got = pick_candidates(films, set(), set(), 500.0, cap_gb=15)
    assert [f.tmdb_id for f in got] == [1, 3]


def test_disk_free_limits_budget() -> None:
    got = pick_candidates(_films(), set(), set(), 8.0, cap_gb=15)
    assert [f.tmdb_id for f in got] == [1, 2]


def test_shelf_and_seen_excluded() -> None:
    got = pick_candidates(_films(), {1}, {2}, 500.0)
    assert [f.tmdb_id for f in got] == [3, 4, 5]


def test_taste_ranks_before_watchlist_order() -> None:
    films = [WatchlistFilm(1, "A", 4.0), WatchlistFilm(2, "B", 4.0, taste=0.9)]
    got = pick_candidates(films, set(), set(), 500.0, cap_films=1)
    assert got[0].tmdb_id == 2


def test_unknown_size_uses_estimate() -> None:
    got = pick_candidates([WatchlistFilm(1, "A", None)], set(), set(), 500.0, cap_gb=15)
    assert len(got) == 1 and got[0].size_gb > 0


def test_offer_only_when_wet_and_candidates() -> None:
    assert build_offer(DRY, [SAT, SUN], _films(), set(), set(), 500.0) is None
    assert build_offer(WET_SAT, [SAT, SUN], [], set(), set(), 500.0) is None
    offer = build_offer(WET_SAT, [SAT, SUN], _films(), set(), set(), 500.0)
    assert offer is not None and len(offer.films) == 3 and "Rain" in offer.text


def test_offer_cold_text() -> None:
    offer = build_offer(COLD_SUN, [SAT, SUN], _films(), set(), set(), 500.0)
    assert offer is not None and "cold" in offer.text.lower()


def test_weekend_order_is_the_same_on_thursday_and_friday() -> None:
    links = [f"film-{i}" for i in range(20)]
    thursday, friday = date(2026, 12, 17), date(2026, 12, 18)
    assert weekend_order(links, thursday) == weekend_order(links, friday)
    assert sorted(weekend_order(links, thursday)) == sorted(links)


def test_weekend_order_changes_from_one_weekend_to_the_next() -> None:
    links = [f"film-{i}" for i in range(20)]
    first = weekend_order(links, date(2026, 12, 17))
    assert first != sorted(links)
    assert first != weekend_order(links, date(2026, 12, 24))


def test_weekend_order_keeps_the_rest_in_place_when_a_film_leaves() -> None:
    links = [f"film-{i}" for i in range(20)]
    full = weekend_order(links, date(2026, 12, 17))
    fewer = weekend_order(links[1:], date(2026, 12, 17))
    assert fewer == [x for x in full if x != links[0]]
