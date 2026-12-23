from datetime import UTC, datetime, timedelta

import pytest

from homeserver.agent_gate import UsageBucket, budget_verdict

NOW = datetime(2026, 12, 20, 12, 30, tzinfo=UTC)


def b(hours_ago: float, tokens: int) -> UsageBucket:
    return UsageBucket(NOW - timedelta(hours=hours_ago), tokens)


@pytest.mark.parametrize(
    ("buckets", "five", "week", "level", "reason_part"),
    [
        ([b(1, 10_000_000)], None, None, "green", "budget check off"),
        ([], 1000, 10_000, "green", "within"),
        ([b(1, 799)], 1000, None, "green", "within"),
        ([b(1, 800)], 1000, None, "amber", "5-hour"),
        ([b(1, 999)], 1000, None, "amber", "5-hour"),
        ([b(1, 1000)], 1000, None, "red", "5-hour"),
        ([b(6, 5000), b(1, 10)], 1000, None, "green", "within"),
        ([b(30, 900), b(2, 100)], None, 1000, "red", "7-day"),
        ([b(24 * 8, 5000)], None, 1000, "green", "within"),
        ([b(1, 850), b(30, 5000)], 1000, 100_000, "amber", "5-hour"),
        ([b(1, 100), b(100, 60_000)], 1000, 60_000, "red", "7-day"),
    ],
)
def test_budget_verdict_table(
    buckets: list[UsageBucket], five: int | None, week: int | None, level: str, reason_part: str
) -> None:
    v = budget_verdict(buckets, NOW, five, week)
    assert v.level == level
    assert reason_part in v.reason


def test_sums_cover_both_windows() -> None:
    v = budget_verdict([b(1, 5), b(10, 7), b(24 * 8, 100)], NOW, None, None)
    assert (v.five_hour_tokens, v.week_tokens) == (5, 12)


def test_zero_limit_counts_as_unset() -> None:
    assert budget_verdict([b(1, 5)], NOW, 0, 0).level == "green"
