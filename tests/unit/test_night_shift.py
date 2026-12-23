from datetime import UTC, datetime, timedelta

import pytest

from homeserver.field_warnings import FieldWarning
from homeserver.night_shift import (
    InvalidSince,
    Recovery,
    Shipped,
    build_night_shift,
    clamp_since,
)
from homeserver.sources.base import SourceStatus

NOW = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
SINCE = NOW - timedelta(hours=10)


def pr(number: int, hours_ago: float, closes: list[int] | None = None) -> Shipped:
    return Shipped("pr", number, f"PR {number}", NOW - timedelta(hours=hours_ago), closes or [])


def test_clamp_older_than_14_days() -> None:
    since, clamped = clamp_since(NOW - timedelta(days=30), NOW)
    assert clamped and since == NOW - timedelta(days=14)
    assert clamp_since(SINCE, NOW) == (SINCE, False)


def test_field_warnings_pass_through() -> None:
    warning = FieldWarning("garmin", "resting_hr", 3, 0.97)
    result = build_night_shift(SINCE, NOW, [], [], [], [], [warning])
    assert result.field_warnings == [warning]
    assert build_night_shift(SINCE, NOW, [], [], [], []).field_warnings == []


def test_future_and_naive_since_are_rejected() -> None:
    with pytest.raises(InvalidSince):
        clamp_since(NOW + timedelta(seconds=1), NOW)
    with pytest.raises(InvalidSince):
        clamp_since(datetime(2026, 12, 1), NOW)


def test_groups_and_ordering() -> None:
    result = build_night_shift(
        SINCE,
        NOW,
        [pr(2, 1, [5]), pr(1, 3), pr(9, 20)],  # #9 is before the window
        [("ynab", "transaction", 2), ("weather", "forecast", 0)],
        [Recovery("garmin", "boom", NOW - timedelta(hours=6), NOW - timedelta(hours=5))],
        [SourceStatus("ynab", None, "HTTP 500", NOW - timedelta(hours=1))],
    )
    assert [s.number for s in result.shipped] == [1, 2]
    assert result.shipped[1].closes == [5] and result.shipped[0].page == "github"
    assert [(n.page, n.count) for n in result.new_records] == [("ynab", 2)]
    assert [r.page for r in result.recovered] == ["garmin"]
    assert [f.page for f in result.failing] == ["ynab"]


def test_recovered_source_that_fails_again_is_only_failing() -> None:
    back = Recovery("garmin", "x", NOW - timedelta(hours=3), NOW - timedelta(hours=2))
    result = build_night_shift(
        SINCE, NOW, [], [], [back], [SourceStatus("garmin", None, "again", NOW)]
    )
    assert result.recovered == [] and [f.page for f in result.failing] == ["garmin"]


def test_empty_when_nothing_happened() -> None:
    result = build_night_shift(SINCE, NOW, [], [], [], [SourceStatus("ynab", NOW, None, NOW)])
    assert not (result.shipped or result.new_records or result.recovered or result.failing)


def test_first_touches_in_the_window_are_listed_in_order() -> None:
    from homeserver.night_shift import FirstTouch

    inside = FirstTouch("claude", "get_budget_summary", "financial", NOW - timedelta(hours=2))
    earlier = FirstTouch("a", "get_sleep", "health", NOW - timedelta(hours=5))
    outside = FirstTouch("old", "get_sleep", "health", NOW - timedelta(hours=30))
    result = build_night_shift(SINCE, NOW, [], [], [], [], first_touches=[inside, earlier, outside])
    assert result.exposure == [earlier, inside]
    assert inside.text == "claude first used get_budget_summary (financial data)"


def test_housekeeping_records_are_not_news() -> None:
    counts = [
        ("todoist", "task_snapshot", 104),
        ("data_diet", "db_size_sample", 55),
        ("agent_runs", "agent_run", 41),
        ("commute", "drive_time", 175),
        ("github", "merged_pr", 25),
        ("ynab", "transaction", 3),
        ("storygraph", "book", 1),
    ]
    result = build_night_shift(SINCE, NOW, [], counts, [], [])
    assert [(n.page, n.kind) for n in result.new_records] == [
        ("ynab", "transaction"),
        ("storygraph", "book"),
    ]


def test_skips_become_one_line_per_agent_since_the_window_start() -> None:
    from homeserver.night_shift import AgentSkip

    def skip(agent: str, hours_ago: float, cls: str) -> AgentSkip:
        return AgentSkip(agent, NOW - timedelta(hours=hours_ago), cls)

    skips = [
        skip("autopilot", 1, "swap"),
        skip("autopilot", 2, "swap"),
        skip("autopilot", 3, "memory"),
        skip("autopilot", 30, "deploy"),  # before the window
        skip("ideas", 4, "running"),
    ]
    result = build_night_shift(SINCE, NOW, [], [], [], [], agent_skips=skips)
    assert [s.text for s in result.agent_skips] == [
        "autopilot skipped 3 ticks: swap, memory",
        "ideas skipped 1 tick: running",
    ]


def test_no_skips_no_line_and_skip_records_are_not_news() -> None:
    result = build_night_shift(SINCE, NOW, [], [("agent_runs", "agent_skip", 3)], [], [])
    assert result.agent_skips == [] and result.new_records == []
