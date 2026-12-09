from datetime import date, timedelta

from homeserver.ship_clock import (
    AMBER_DAYS,
    MIN_HISTORY_DAYS,
    DayPoint,
    project,
)

TODAY = date(2026, 12, 9)  # a Wednesday


def history(
    days: int, per_day: int, queue: int, stalled: int = 0, children: float | None = None
) -> list[DayPoint]:
    return [
        DayPoint(TODAY - timedelta(days=days - 1 - i), per_day, queue, stalled, children)
        for i in range(days)
    ]


def test_fourteen_queued_at_four_per_day_ends_about_day_four() -> None:
    clock = project(history(10, 4, 14), TODAY)
    assert clock.status == "ok"
    assert clock.throughput_per_day == 4
    assert clock.queue == 14
    assert clock.days_high == 4
    assert clock.days_low is not None and clock.days_low <= 3
    assert clock.finish_from == TODAY + timedelta(days=clock.days_low)
    assert clock.finish_to == TODAY + timedelta(days=4)
    assert clock.message == "Everything approved lands Fri to Sun; 14 issues queued, about 4 a day."
    assert not clock.amber


def test_less_than_a_week_of_history_is_not_enough_data() -> None:
    clock = project(history(MIN_HISTORY_DAYS - 1, 4, 14), TODAY)
    assert clock.status == "not_enough_data"
    assert clock.message == "Not enough data"
    assert clock.days_low is None and clock.days_high is None and not clock.amber


def test_amber_only_above_seven_days() -> None:
    at_limit = project(history(10, 2, 14), TODAY)  # exactly 7 days
    assert at_limit.days_high == AMBER_DAYS and not at_limit.amber
    over = project(history(10, 2, 15), TODAY)  # 7.5 days
    assert over.amber


def test_unexpanded_ideas_add_average_children_to_the_queue() -> None:
    clock = project(history(10, 4, 8, children=4.0), TODAY, unexpanded_ideas=2)
    assert clock.queue == 16
    assert clock.days_high == 4


def test_empty_queue_gets_a_hint_and_nothing_to_project() -> None:
    clock = project(history(10, 4, 0), TODAY)
    assert clock.status == "empty"
    assert clock.hint is not None and "approve" in clock.hint.lower()
    assert clock.days_high is None and not clock.amber


def test_zero_throughput_with_a_queue_is_stalled() -> None:
    clock = project(history(10, 0, 5), TODAY)
    assert clock.status == "no_throughput"
    assert clock.days_high is None


def test_stalled_needs_human_issues_are_reported() -> None:
    clock = project(history(10, 4, 14, stalled=3), TODAY)
    assert clock.stalled_human == 3
    assert "3 waiting on you" in clock.message


def test_uses_only_the_trailing_window_for_throughput() -> None:
    old = [DayPoint(TODAY - timedelta(days=40 + i), 20, 1, 0, None) for i in range(5)]
    clock = project(old + history(10, 2, 6), TODAY)
    assert clock.throughput_per_day == 2


def test_under_a_day_reads_as_today() -> None:
    clock = project(history(10, 4, 2), TODAY)
    assert clock.message.startswith("Everything approved lands today")


def test_what_if_adds_ideas_at_the_average_children() -> None:
    from homeserver.ship_clock import what_if

    result = what_if(history(10, 4, 14, children=4.0), TODAY, 2)
    assert result.before.queue == 14
    assert result.after.queue == 22  # two ideas at four children each
    assert result.after.days_high == 6
    assert result.ideas == 2
    assert result.before.days_high == 4


def test_what_if_is_pure_and_zero_ideas_changes_nothing() -> None:
    from homeserver.ship_clock import what_if

    samples = history(10, 4, 14, children=4.0)
    result = what_if(samples, TODAY, 0)
    assert result.before == result.after
    assert samples == history(10, 4, 14, children=4.0)


def test_what_if_without_history_is_not_enough_data() -> None:
    from homeserver.ship_clock import what_if

    assert what_if([], TODAY, 1).after.status == "not_enough_data"
