from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from homeserver.core.config import Settings
from homeserver.queries import ClaudeUsageResult, get_claude_usage
from homeserver.sources.base import Record
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 25, 15, 30, tzinfo=UTC)  # Wednesday 16:30 in Copenhagen


class UsageRepo:
    def __init__(self, records: list[Record]) -> None:
        self.records = records

    def list_records(self, source: str, kind: str, since: datetime | None = None) -> list[Record]:
        assert (source, kind) == ("claude_usage", "usage_hour")
        return sorted(
            (r for r in self.records if since is None or r.observed_at >= since),
            key=lambda r: r.observed_at,
        )


def rec(
    hour: datetime,
    model: str = "claude-opus-4-5",
    project: str = "HomeServer",
    i: int = 0,
    o: int = 0,
    cr: int = 0,
    cw: int = 0,
) -> Record:
    payload: dict[str, Any] = {
        "hour": hour.isoformat(),
        "model": model,
        "project": project,
        "input_tokens": i,
        "output_tokens": o,
        "cache_read_tokens": cr,
        "cache_write_tokens": cw,
        "message_count": 1,
    }
    return Record(
        "claude_usage", "usage_hour", f"{hour:%Y-%m-%dT%H}|{model}|{project}", payload, hour
    )


def settings(**extra: Any) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None, database_url="postgresql://x", home_lat=1.0, home_lon=2.0, **extra
    )


def run(
    records: list[Record],
    granularity: str = "auto",
    start: datetime | None = None,
    end: datetime | None = None,
    now: datetime = NOW,
    **extra: Any,
) -> ClaudeUsageResult:
    return get_claude_usage(
        UsageRepo(records),  # type: ignore[arg-type]
        settings(**extra),
        FixedClock(now),
        granularity,
        start,
        end,
    )


@pytest.mark.parametrize(
    ("span", "expected"),
    [
        (timedelta(hours=1), "hour"),
        (timedelta(hours=48), "hour"),
        (timedelta(hours=49), "day"),
        (timedelta(days=31), "day"),
        (timedelta(days=32), "week"),
        (timedelta(days=186), "week"),
        (timedelta(days=187), "month"),
        (timedelta(days=700), "month"),
    ],
)
def test_auto_granularity(span: timedelta, expected: str) -> None:
    result = run([], "auto", NOW - span, NOW)
    assert result.granularity == expected


def test_explicit_granularity_is_kept() -> None:
    assert run([], "week", NOW - timedelta(hours=5), NOW).granularity == "week"


def test_default_window_is_last_seven_days_by_day() -> None:
    result = run([])
    assert result.granularity == "day"
    assert result.end == NOW
    assert result.start == datetime(2026, 11, 18, tzinfo=UTC) + timedelta(
        hours=-1
    )  # local midnight


def test_bad_granularity_and_range() -> None:
    with pytest.raises(ValueError, match="granularity"):
        run([], "year")
    with pytest.raises(ValueError, match="before"):
        run([], "day", NOW, NOW - timedelta(days=1))


def test_day_buckets_use_copenhagen_midnight() -> None:
    # 22:30 UTC on the 24th is 23:30 local (24th); 23:00 UTC is 00:00 local on the 25th.
    records = [
        rec(datetime(2026, 11, 24, 22, 0, tzinfo=UTC), o=10),
        rec(datetime(2026, 11, 24, 23, 0, tzinfo=UTC), o=100),
    ]
    result = run(records, "day", datetime(2026, 11, 24, 0, 0, tzinfo=UTC), NOW)
    by_start = {b.start.isoformat(): b.output_tokens for b in result.buckets}
    assert by_start["2026-11-24T00:00:00+01:00"] == 10
    assert by_start["2026-11-25T00:00:00+01:00"] == 100


def test_day_buckets_across_dst_change() -> None:
    # Clocks went forward on 2027-03-28: that local day is 23 hours long.
    now = datetime(2027, 3, 30, 12, 0, tzinfo=UTC)
    records = [
        rec(datetime(2027, 3, 27, 23, 0, tzinfo=UTC), o=1),  # 00:00 local on the 28th (+01:00)
        rec(datetime(2027, 3, 28, 21, 0, tzinfo=UTC), o=2),  # 23:00 local on the 28th (+02:00)
        rec(datetime(2027, 3, 28, 22, 0, tzinfo=UTC), o=4),  # 00:00 local on the 29th
    ]
    result = run(records, "day", datetime(2027, 3, 27, 12, 0, tzinfo=UTC), now)
    got = {b.start.date().isoformat(): b.output_tokens for b in result.buckets}
    assert got["2027-03-28"] == 3
    assert got["2027-03-29"] == 4
    starts = {b.start.date().isoformat(): b for b in result.buckets}
    day = starts["2027-03-28"]
    assert day.end.astimezone(UTC) - day.start.astimezone(UTC) == timedelta(hours=23)


def test_empty_buckets_are_included() -> None:
    result = run([], "day", NOW - timedelta(days=3), NOW)
    assert [b.total_tokens for b in result.buckets] == [0, 0, 0, 0]


def test_week_buckets_start_on_monday() -> None:
    records = [
        rec(datetime(2026, 11, 22, 12, 0, tzinfo=UTC), o=5),  # Sunday
        rec(datetime(2026, 11, 23, 12, 0, tzinfo=UTC), o=7),  # Monday
    ]
    result = run(records, "week", datetime(2026, 11, 16, tzinfo=UTC), NOW)
    assert [(b.start.date().isoformat(), b.output_tokens) for b in result.buckets] == [
        ("2026-11-16", 5),
        ("2026-11-23", 7),
    ]


def test_month_buckets() -> None:
    records = [
        rec(datetime(2026, 10, 31, 23, 30, tzinfo=UTC), o=3),  # Nov 1 00:30 local
        rec(datetime(2026, 10, 15, 12, 0, tzinfo=UTC), o=9),
    ]
    result = run(records, "month", datetime(2026, 10, 1, tzinfo=UTC), NOW)
    assert [(b.start.date().isoformat(), b.output_tokens) for b in result.buckets] == [
        ("2026-10-01", 9),
        ("2026-11-01", 3),
    ]


def test_hour_buckets() -> None:
    records = [rec(datetime(2026, 11, 25, 14, 0, tzinfo=UTC), i=1, o=2, cr=3, cw=4)]
    result = run(records, "hour", NOW - timedelta(hours=3), NOW)
    assert len(result.buckets) == 4
    last = next(b for b in result.buckets if b.total_tokens)
    assert (
        last.input_tokens,
        last.output_tokens,
        last.cache_read_tokens,
        last.cache_write_tokens,
    ) == (
        1,
        2,
        3,
        4,
    )
    assert last.total_tokens == 10


def test_breakdowns_sum_to_totals() -> None:
    h = datetime(2026, 11, 25, 10, 0, tzinfo=UTC)
    records = [
        rec(h, "claude-opus-4-5", "A", i=1000, o=2000, cr=30000, cw=400),
        rec(h, "claude-sonnet-4-5", "A", i=5, o=6, cr=7, cw=8),
        rec(h - timedelta(days=1), "claude-sonnet-4-5", "B", i=50, o=60, cr=70, cw=80),
        rec(h - timedelta(days=1), "mystery-model", "B", i=1, o=1),
    ]
    result = run(records, "day", NOW - timedelta(days=3), NOW)
    total = result.totals
    assert total.total_tokens == sum(b.total_tokens for b in result.buckets)
    assert total.estimated_cost_usd == pytest.approx(
        sum(b.estimated_cost_usd for b in result.buckets)
    )
    for group in (result.by_model, result.by_project):
        assert sum(g.total_tokens for g in group) == total.total_tokens
        assert sum(g.estimated_cost_usd for g in group) == pytest.approx(total.estimated_cost_usd)
    kinds = {k.kind: k for k in result.by_token_kind}
    assert set(kinds) == {"input", "output", "cache_read", "cache_write"}
    assert sum(k.tokens for k in result.by_token_kind) == total.total_tokens
    assert sum(k.estimated_cost_usd for k in result.by_token_kind) == pytest.approx(
        total.estimated_cost_usd
    )
    assert kinds["input"].tokens == 1000 + 5 + 50 + 1
    assert {g.key for g in result.by_project} == {"A", "B"}


def test_cost_estimate_and_unknown_model_flag() -> None:
    h = datetime(2026, 11, 25, 10, 0, tzinfo=UTC)
    prices = {"opus": {"input": 10, "output": 20, "cache_read": 1, "cache_write": 12}}
    records = [
        rec(h, "claude-opus-x", i=1_000_000, o=500_000, cr=2_000_000, cw=1_000_000),
        rec(h, "mystery", i=1_000_000),
    ]
    result = run(records, "day", NOW - timedelta(days=1), NOW, claude_usage_prices=prices)
    models = {g.key: g for g in result.by_model}
    assert models["claude-opus-x"].estimated_cost_usd == pytest.approx(10 + 10 + 2 + 12)
    assert models["claude-opus-x"].cost_estimated is True
    assert models["mystery"].estimated_cost_usd == 0
    assert models["mystery"].cost_estimated is False
    assert result.totals.cost_estimated is False
    assert result.totals.estimated_cost_usd == pytest.approx(34)


def test_default_prices_cover_current_families() -> None:
    h = datetime(2026, 11, 25, 10, 0, tzinfo=UTC)
    for model in ("claude-opus-4-5", "claude-sonnet-4-5", "claude-haiku-4-5"):
        result = run([rec(h, model, o=1_000_000)], "day", NOW - timedelta(days=1), NOW)
        assert result.totals.cost_estimated is True
        assert result.totals.estimated_cost_usd > 0


def test_longest_price_key_wins() -> None:
    h = datetime(2026, 11, 25, 10, 0, tzinfo=UTC)
    prices = {
        "opus": {"input": 1, "output": 1, "cache_read": 1, "cache_write": 1},
        "opus-4-1": {"input": 9, "output": 9, "cache_read": 9, "cache_write": 9},
    }
    result = run(
        [rec(h, "claude-opus-4-1-2025", i=1_000_000)],
        "day",
        NOW - timedelta(days=1),
        NOW,
        claude_usage_prices=prices,
    )
    assert result.totals.estimated_cost_usd == pytest.approx(9)


def test_headlines_and_change_against_previous_period() -> None:
    def o(at: datetime, n: int) -> Record:
        return rec(at, o=n)

    records = [
        o(datetime(2026, 11, 25, 15, 0, tzinfo=UTC), 300),  # this hour
        o(datetime(2026, 11, 25, 14, 0, tzinfo=UTC), 100),  # previous hour (and this week)
        o(datetime(2026, 11, 24, 12, 0, tzinfo=UTC), 100),  # this week
        o(datetime(2026, 11, 18, 12, 0, tzinfo=UTC), 250),  # previous week, this month
        o(datetime(2026, 10, 20, 12, 0, tzinfo=UTC), 200),  # previous month
    ]
    h = run(records).headlines
    assert h.this_hour.tokens == 300
    assert h.this_hour.previous_tokens == 100
    assert h.this_hour.change_tokens_pct == 200.0
    assert h.this_week.tokens == 500  # Mon 23rd 00:00 local onwards
    assert h.this_week.previous_tokens == 250
    assert h.this_week.change_tokens_pct == 100.0
    assert h.this_month.tokens == 750
    assert h.this_month.previous_tokens == 200
    assert h.this_month.change_tokens_pct == 275.0


def test_change_is_null_when_previous_is_zero() -> None:
    records = [rec(datetime(2026, 11, 25, 15, 0, tzinfo=UTC), o=10)]
    h = run(records).headlines
    assert h.this_hour.previous_tokens == 0
    assert h.this_hour.change_tokens_pct is None
    assert h.this_hour.change_cost_pct is None


def test_headlines_ignore_the_requested_window() -> None:
    records = [rec(datetime(2026, 11, 25, 15, 0, tzinfo=UTC), o=10)]
    result = run(records, "day", NOW - timedelta(days=60), NOW - timedelta(days=50))
    assert result.totals.total_tokens == 0
    assert result.headlines.this_hour.tokens == 10


def test_too_many_buckets_rejected() -> None:
    with pytest.raises(ValueError, match="buckets"):
        run([], "hour", NOW - timedelta(days=900), NOW)
