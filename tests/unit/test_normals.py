import random
from datetime import date, timedelta

import pytest

from homeserver.normals import percentile, unusual

YEARS = range(1991, 2021)
Rows = list[tuple[date, float | None]]


def history(day: date, base: float = 2.0) -> Rows:
    """30 years of days around `day` with temperatures spread over base-3 .. base+3."""
    rows: Rows = []
    for year in YEARS:
        centre = date(year, day.month, day.day)
        for offset in range(-10, 11):
            rows.append((centre + timedelta(days=offset), base + ((year * 7 + offset * 3) % 7) - 3))
    return rows


def test_percentile_interpolates() -> None:
    assert percentile([1.0, 2.0, 3.0, 4.0], 50) == 2.5
    assert percentile([5.0], 97) == 5.0
    assert percentile([4.0, 1.0], 0) == 1.0
    with pytest.raises(ValueError):
        percentile([], 50)


def test_extreme_cold_day_is_flagged_with_since_phrase() -> None:
    day = date(2026, 12, 4)
    rows = [(d, -9.0 if d == date(2010, 12, 4) else t) for d, t in history(day)]
    hit = unusual(day, -8.0, rows)
    assert hit is not None
    assert hit.direction == "cold"
    assert hit.phrase == "Coldest 4 December since 2010"


def test_warm_record_phrase() -> None:
    day = date(2026, 12, 4)
    hit = unusual(day, 20.0, history(day))
    assert hit is not None
    assert hit.direction == "warm"
    assert hit.phrase == "Warmest 4 December since records began in 1991"


def test_median_day_returns_nothing() -> None:
    day = date(2026, 12, 4)
    assert unusual(day, 2.0, history(day)) is None


def test_margin_guard_blocks_barely_outside_narrow_spread() -> None:
    day = date(2026, 12, 4)
    rows: Rows = [(date(y, 12, 1 + i), 5.0 + (y % 3) * 0.1) for y in YEARS for i in range(8)]
    assert unusual(day, 6.0, rows) is None  # above p97 but under 2 degrees from the median


def test_too_little_history_gives_nothing() -> None:
    day = date(2026, 12, 4)
    assert unusual(day, -30.0, history(day)[:20]) is None


def test_window_wraps_over_year_end() -> None:
    day = date(2026, 12, 30)
    rows: Rows = []
    for year in YEARS:
        for offset in range(-6, 7):  # 24 Dec .. 5 Jan, straddling the new year
            rows.append((date(year, 12, 30) + timedelta(days=offset), float((year + offset) % 3)))
    assert any(d.month == 1 for d, _ in rows)
    hit = unusual(day, 15.0, rows)
    assert hit is not None and hit.direction == "warm"
    # The same January days, for a day in early January, are inside its window too.
    assert unusual(date(2027, 1, 3), 15.0, rows) is not None


def test_none_values_are_ignored() -> None:
    day = date(2026, 12, 4)
    assert unusual(day, 2.0, [*history(day), (date(2000, 12, 4), None)]) is None


def test_fires_roughly_once_or_twice_a_month_and_is_deterministic() -> None:
    rng = random.Random(1)  # noqa: S311  deterministic fixture
    base: Rows = []
    for year in YEARS:
        for n in range(365):
            base.append((date(year, 1, 1) + timedelta(days=n), 5 + rng.gauss(0, 3)))
    hits = 0
    for n in range(360):
        hit = unusual(date(2021, 1, 1) + timedelta(days=n), 5 + rng.gauss(0, 3), base)
        hits += hit is not None
    assert 6 <= hits <= 30  # 12 months at 1-2 days each is 12-24; allow some sampling noise
    assert unusual(date(2021, 3, 3), 15.0, base) == unusual(date(2021, 3, 3), 15.0, base)


def test_review_unusual_picks_the_most_extreme_day_or_none() -> None:
    from homeserver.normals import review_unusual_line

    day = date(2026, 12, 4)
    hist = history(day)
    temps = {date(2026, 12, 3): 2.0, day: 20.0, date(2026, 12, 5): -9.0}
    line = review_unusual_line(temps, hist)
    assert line is not None
    assert line.startswith("Most unusual day: Fri 4 December, 20.0 C")
    assert "Warmest 4 December" in line
    assert review_unusual_line({date(2026, 12, 3): 2.0}, hist) is None
    assert review_unusual_line({day: 20.0}, []) is None
