from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.gapreads import Candidate, GapRead, gap_reads
from homeserver.pencil import PencilSettings, free_gaps

TZ = ZoneInfo("Europe/Copenhagen")
NOW = datetime(2026, 12, 7, 8, 0, tzinfo=TZ)  # Monday 08:00
MON, TUE = date(2026, 12, 7), date(2026, 12, 8)


def at(day: date, h: int, m: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, h, m, tzinfo=TZ)


def gap(day: date, h: int, m: int, minutes: int) -> tuple[datetime, datetime]:
    start = at(day, h, m)
    return (start, start + timedelta(minutes=minutes))


def cand(cid: str, minutes: int, saved_days_ago: int = 1) -> Candidate:
    return Candidate(cid, minutes, NOW - timedelta(days=saved_days_ago))


def ids(reads: list[GapRead]) -> list[str]:
    return [r.id for r in reads]


def test_picks_the_longest_article_that_fits() -> None:
    out = gap_reads([gap(MON, 10, 0, 20)], [cand("a", 8), cand("b", 18), cand("c", 25)], set(), NOW)
    assert out == [GapRead("b", 18, at(MON, 10), at(MON, 10, 20))]


def test_equal_to_the_gap_length_fits() -> None:
    assert ids(gap_reads([gap(MON, 10, 0, 15)], [cand("a", 15)], set(), NOW)) == ["a"]


def test_tie_goes_to_the_oldest_saved() -> None:
    cands = [cand("new", 10, 2), cand("old", 10, 30), cand("mid", 10, 9)]
    assert ids(gap_reads([gap(MON, 10, 0, 15)], cands, set(), NOW)) == ["old"]


def test_full_tie_is_broken_by_id_regardless_of_input_order() -> None:
    a, b = cand("a", 10), cand("b", 10)
    one = gap_reads([gap(MON, 10, 0, 15)], [a, b], set(), NOW)
    two = gap_reads([gap(MON, 10, 0, 15)], [b, a], set(), NOW)
    assert one == two and ids(one) == ["a"]


def test_each_article_is_used_once() -> None:
    gaps = [gap(MON, 10, 0, 20), gap(MON, 11, 0, 20)]
    out = gap_reads(gaps, [cand("a", 18), cand("b", 12)], set(), NOW)
    assert ids(out) == ["a", "b"]


def test_one_article_and_two_gaps_gives_one_read() -> None:
    gaps = [gap(MON, 10, 0, 20), gap(MON, 11, 0, 20)]
    assert ids(gap_reads(gaps, [cand("a", 18)], set(), NOW)) == ["a"]


def test_gaps_outside_10_to_25_minutes_are_ignored() -> None:
    gaps = [gap(MON, 9, 0, 9), gap(MON, 10, 0, 26), gap(MON, 11, 0, 10), gap(MON, 12, 0, 25)]
    out = gap_reads(gaps, [cand("a", 5), cand("b", 6)], set(), NOW)
    assert [(r.start.hour, r.id) for r in out] == [(11, "b"), (12, "a")]


def test_max_two_per_day() -> None:
    gaps = [gap(MON, 9, 0, 15), gap(MON, 10, 0, 15), gap(MON, 11, 0, 15), gap(TUE, 9, 0, 15)]
    out = gap_reads(gaps, [cand(str(i), 10, i + 1) for i in range(5)], set(), NOW)
    assert [r.start.day for r in out] == [7, 7, 8]


def test_evening_gaps_are_excluded_and_straddling_gaps_clipped() -> None:
    gaps = [gap(MON, 17, 0, 20), gap(MON, 18, 30, 20), gap(MON, 16, 50, 20)]
    assert gap_reads(gaps, [cand("a", 10)], set(), NOW) == [
        GapRead("a", 10, at(MON, 16, 50), at(MON, 17, 0))
    ]


def test_gap_straddling_evening_is_clipped_below_ten_minutes() -> None:
    assert gap_reads([gap(MON, 16, 55, 20)], [cand("a", 3)], set(), NOW) == []


def test_skipped_articles_are_excluded() -> None:
    out = gap_reads([gap(MON, 10, 0, 20)], [cand("a", 18), cand("b", 12)], {"a"}, NOW)
    assert ids(out) == ["b"]


def test_past_gaps_are_ignored_and_current_gap_is_clipped() -> None:
    now = at(MON, 10, 5)
    gaps = [gap(MON, 9, 0, 20), gap(MON, 10, 0, 25)]  # second has 20 min left
    out = gap_reads(gaps, [cand("a", 22), cand("b", 20)], set(), now)
    assert out == [GapRead("b", 20, at(MON, 10, 5), at(MON, 10, 25))]


def test_nothing_without_qualifying_gap_or_reading_times() -> None:
    assert gap_reads([gap(MON, 10, 0, 5)], [cand("a", 3)], set(), NOW) == []
    assert gap_reads([gap(MON, 10, 0, 20)], [], set(), NOW) == []
    assert gap_reads([gap(MON, 10, 0, 20)], [cand("a", 0), cand("b", 40)], set(), NOW) == []
    assert gap_reads([], [cand("a", 5)], set(), NOW) == []


def test_free_gaps_exclude_busy_buffer_lunch_and_weekends() -> None:
    busy = [(at(MON, 9, 0), at(MON, 10, 0)), (at(MON, 10, 40), at(MON, 11, 30))]
    gaps = free_gaps(busy, 7, PencilSettings(), NOW)
    mon = [g for g in gaps if g[0].date() == MON]
    # 09-10 busy +10 buffer -> free from 10:10; next event starts 10:40 -> buffer to 10:30
    assert mon[0] == (at(MON, 10, 10), at(MON, 10, 30))
    assert mon[1] == (at(MON, 11, 40), at(MON, 12, 0))
    assert mon[2] == (at(MON, 13, 0), at(MON, 17, 0))
    assert all(g[0].weekday() < 5 for g in gaps)
