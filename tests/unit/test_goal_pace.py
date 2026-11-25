from datetime import date

import pytest

from homeserver.goals import pace

START = date(2026, 1, 1)
END = date(2026, 1, 11)  # 11 days inclusive


def test_period_start_expects_nothing() -> None:
    p = pace(10, 0, START, END, START)
    assert p.expected_fraction == 0
    assert p.status == "on_pace"
    assert p.days_left == 10
    assert p.projected_total == 0


def test_progress_at_period_start_is_ahead() -> None:
    assert pace(10, 1, START, END, START).status == "ahead"


def test_after_period_end_expects_everything() -> None:
    p = pace(10, 8, START, END, date(2026, 3, 1))
    assert p.expected_fraction == 1
    assert p.status == "behind"
    assert p.days_left == 0


def test_before_period_start_clamps_to_zero() -> None:
    assert pace(10, 0, START, END, date(2025, 12, 1)).expected_fraction == 0


@pytest.mark.parametrize(
    ("progress", "status"),
    [
        (10, "done"),
        (12, "done"),
        (5.25, "ahead"),  # expected 5 -> 1.05 boundary is ahead
        (5.24, "on_pace"),
        (4.5, "on_pace"),  # 0.9 boundary is on pace
        (4.49, "behind"),
    ],
)
def test_status_boundaries(progress: float, status: str) -> None:
    # 10 elapsed days of 20: expected = 5 of 10
    p = pace(10, progress, date(2026, 1, 1), date(2026, 1, 20), date(2026, 1, 11))
    assert p.expected_fraction == 0.5
    assert p.status == status


def test_fraction_and_projection() -> None:
    p = pace(10, 2, date(2026, 1, 1), date(2026, 1, 20), date(2026, 1, 11))
    assert p.fraction == 0.2
    assert p.projected_total == 4  # 2 in half the period
    assert p.days_left == 9


def test_done_wins_even_before_expected() -> None:
    assert pace(1, 1, START, END, START).status == "done"
