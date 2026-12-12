from datetime import date

from homeserver.company_review import company_line, nudge_due, quiet_streak

MON = date(2026, 11, 16)
SUN = date(2026, 11, 22)


def test_line_names_count_median_and_empty_evenings() -> None:
    counts = [3, 3, 3, 4, 3, 2]
    line = company_line(counts, [date(2026, 11, 20)], MON, date(2026, 11, 23))
    assert line == (
        "2 evenings with company this week, your 6-week median is 3; "
        "Thursday and Saturday stayed empty."
    )


def test_line_uses_still_empty_for_the_running_week_and_singular() -> None:
    line = company_line(
        [1, 1, 1], [date(2026, 11, 19), date(2026, 11, 21)], MON, date(2026, 11, 18)
    )
    assert line == (
        "1 evening with company this week, your 3-week median is 1; Friday is still empty."
    )


def test_line_without_empty_evenings_has_no_tail() -> None:
    assert company_line([2, 2, 2], [date(2026, 11, d) for d in (19, 20, 21)], MON, SUN) == (
        "2 evenings with company this week, your 3-week median is 2."
    )


def test_line_hidden_below_three_weeks_of_history() -> None:
    assert company_line([2, 3], [], MON, SUN) is None
    assert company_line([], [], MON, SUN) is None


def test_median_with_half_is_shown_with_one_decimal() -> None:
    assert "median is 2.5" in (company_line([2, 3, 2, 3], [], MON, SUN) or "")


def test_quiet_streak_counts_weeks_below_the_median() -> None:
    assert quiet_streak([4, 4, 4, 4, 1, 1, 1]) == 3
    assert quiet_streak([1, 4, 4, 4, 4, 1, 2]) == 2
    assert quiet_streak([3, 3, 3]) == 0
    assert quiet_streak([0, 0, 0]) == 0


def test_nudge_fires_at_three_weeks_then_not_for_four_weeks() -> None:
    assert not nudge_due(2)
    assert nudge_due(3)
    assert not any(nudge_due(n) for n in (4, 5, 6))
    assert nudge_due(7)
    assert not nudge_due(0)
