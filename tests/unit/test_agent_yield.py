from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.agent_yield import (
    GRACE,
    RunWindow,
    UsageHour,
    YieldEvent,
    apportion_tokens,
    compute_yield,
)

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
TZ = ZoneInfo("UTC")


def t(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=UTC)


def run(agent: str, start: datetime, minutes: int = 30, code: int | None = 0) -> RunWindow:
    return RunWindow(agent, start, start + timedelta(minutes=minutes), code)


def test_apportion_by_overlap_share() -> None:
    usage = [UsageHour(t(9, 10), 600_000), UsageHour(t(9, 11), 300_000)]
    # 10:30-11:15: half of hour 10 and a quarter of hour 11
    assert apportion_tokens(usage, t(9, 10, 30), t(9, 11, 15)) == 300_000 + 75_000
    assert apportion_tokens(usage, t(9, 5), t(9, 6)) == 0


def test_apportion_zero_length_window_is_zero() -> None:
    assert apportion_tokens([UsageHour(t(9, 10), 100)], t(9, 10, 5), t(9, 10, 5)) == 0


def test_grace_window_counts_late_merges_only_within_ten_minutes() -> None:
    assert timedelta(minutes=10) == GRACE
    r = run("autopilot", t(9, 10), 30)  # ends 10:30
    events = [
        YieldEvent("merged_pr", 1, t(9, 10, 29), False),
        YieldEvent("merged_pr", 2, t(9, 10, 39), False),  # inside the grace
        YieldEvent("merged_pr", 3, t(9, 10, 41), False),  # too late
        YieldEvent("merged_pr", 4, t(9, 9, 59), False),  # before
        YieldEvent("closed_issue", 5, t(9, 10, 20), False),
        YieldEvent("created_issue", 6, t(9, 10, 20), False),
    ]
    out = compute_yield([r], [], events, NOW, 7, TZ)
    row = out.runs[0]
    assert (row.merged_prs, row.closed_issues, row.created_issues) == (2, 1, 1)
    assert row.shipped == 2  # autopilot ships merged PRs


def test_creators_ship_created_issues() -> None:
    out = compute_yield(
        [run("ideas", t(9, 3))], [], [YieldEvent("created_issue", 9, t(9, 3, 5), False)], NOW, 7, TZ
    )
    assert out.runs[0].shipped == 1
    assert out.runs[0].tokens_per_shipped is None  # no tokens, nothing to divide


def test_overlapping_runs_are_flagged_and_others_are_not() -> None:
    runs = [
        run("autopilot", t(9, 10), 60),
        run("merger", t(9, 10, 30), 10),
        run("janitor", t(9, 5), 10),
    ]
    out = compute_yield(runs, [], [], NOW, 7, TZ)
    flags = {r.agent: r.overlap for r in out.runs}
    assert flags == {"autopilot": True, "merger": True, "janitor": False}


def test_idle_burn_flagged_when_above_median_and_nothing_shipped() -> None:
    runs = [run("autopilot", t(2 + i, 4)) for i in range(4)] + [run("autopilot", t(8, 4))]
    usage = [UsageHour(t(2 + i, 4), 1_000_000) for i in range(4)]  # 0.5M per 30 min run
    usage.append(UsageHour(t(8, 4), 2_400_000))  # 1.2M for the last run
    out = compute_yield(runs, usage, [], NOW, 28, TZ)
    by_start = {r.start: r for r in out.runs}
    assert by_start[t(8, 4)].tokens == 1_200_000 and by_start[t(8, 4)].idle_burn is True
    assert by_start[t(2, 4)].idle_burn is False  # equal to the median is not above it
    agg = out.agents[0]
    assert agg.agent == "autopilot" and agg.idle_burn_runs == 1


def test_run_that_shipped_is_not_idle_burn() -> None:
    runs = [run("autopilot", t(2 + i, 4)) for i in range(3)] + [run("autopilot", t(8, 4))]
    usage = [UsageHour(t(2 + i, 4), 1_000_000) for i in range(3)] + [UsageHour(t(8, 4), 2_400_000)]
    events = [YieldEvent("merged_pr", n, t(8, 4, 10 + n), False) for n in range(3)]
    out = compute_yield(runs, usage, events, NOW, 7, TZ)
    last = next(r for r in out.runs if r.start == t(8, 4))
    assert last.merged_prs == 3 and last.shipped == 3 and last.idle_burn is False
    assert last.tokens_per_shipped == 400_000


def test_median_uses_four_weeks_not_the_requested_window() -> None:
    old = [run("autopilot", t(9, 4) - timedelta(days=d, hours=-1)) for d in (10, 12, 14)]
    recent = run("autopilot", t(9, 4))
    usage = [UsageHour((r.start).replace(minute=0), 2_000_000) for r in old]
    usage.append(UsageHour(t(9, 4), 1_200_000))  # 0.6M for the recent 30 minutes
    out = compute_yield([*old, recent], usage, [], NOW, 1, TZ)
    assert len(out.runs) == 1  # only the requested day is listed
    assert out.runs[0].idle_burn is False  # 0.6M is below the 1M median of old runs and itself


def test_running_run_ends_now_and_is_never_idle_burn() -> None:
    r = RunWindow("breakdown", NOW - timedelta(minutes=30), None, None)
    out = compute_yield([r], [UsageHour(t(9, 11), 999_999_999)], [], NOW, 7, TZ)
    assert out.runs[0].running is True and out.runs[0].idle_burn is False


def test_aggregates_per_agent_and_week() -> None:
    runs = [run("autopilot", t(1, 4)), run("autopilot", t(8, 4))]
    usage = [UsageHour(t(1, 4), 2_000_000), UsageHour(t(8, 4), 4_000_000)]
    events = [YieldEvent("merged_pr", 1, t(8, 4, 5), False)]
    out = compute_yield(runs, usage, events, NOW, 30, TZ)
    agg = out.agents[0]
    assert (agg.runs, agg.tokens, agg.merged_prs) == (2, 3_000_000, 1)
    assert agg.tokens_per_merged_pr == 3_000_000
    weeks = {w.week_start.isoformat(): w for w in agg.weeks}
    assert set(weeks) == {"2026-11-30", "2026-12-07"}  # Mondays
    assert weeks["2026-12-07"].tokens == 2_000_000 and weeks["2026-12-07"].merged_prs == 1
    assert weeks["2026-11-30"].tokens_per_merged_pr is None


def test_no_runs_gives_empty_results() -> None:
    out = compute_yield([], [UsageHour(t(9, 10), 5)], [], NOW, 28, TZ)
    assert out.runs == [] and out.agents == []
    assert out.approximate is True and "approximate" in out.note.lower()


def test_review_line_summarises_agents_and_idle_burn() -> None:
    from homeserver.agent_yield import yield_review_text

    runs = [run("autopilot", t(2 + i, 4)) for i in range(3)] + [run("ideas", t(3, 3))]
    usage = [UsageHour(t(2, 4), 4_000_000), UsageHour(t(3, 4), 4_200_000), UsageHour(t(4, 4), 0)]
    usage.append(UsageHour(t(3, 3), 1_200_000))
    events = [YieldEvent("merged_pr", n, t(2, 4, 5), False) for n in range(3)]
    events += [YieldEvent("created_issue", n, t(3, 3, 5), False) for n in range(6)]
    line = yield_review_text(compute_yield(runs, usage, events, NOW, 28, TZ))
    assert line is not None
    assert line.startswith("autopilot 4.1M tokens, 3 PRs; ideas 0.6M tokens, 6 issues")


def test_review_line_none_without_runs_and_mentions_idle_burn() -> None:
    from homeserver.agent_yield import yield_review_text

    assert yield_review_text(compute_yield([], [], [], NOW, 7, TZ)) is None
    runs = [run("merger", t(2 + i, 4)) for i in range(3)] + [run("merger", t(8, 4))]
    usage = [UsageHour(t(2 + i, 4), 1_000_000) for i in range(3)] + [UsageHour(t(8, 4), 4_000_000)]
    line = yield_review_text(compute_yield(runs, usage, [], NOW, 28, TZ))
    assert line is not None and line.endswith("1 idle-burn run")


def test_skipped_ticks_per_agent_within_the_window() -> None:
    from homeserver.agent_yield import SkipTick

    skips = [
        SkipTick("autopilot", t(9, 8)),
        SkipTick("autopilot", t(9, 9)),
        SkipTick("autopilot", t(9, 10)),
        SkipTick("autopilot", t(1, 10)),  # before the 7-day window
        SkipTick("ideas", t(8, 10)),
    ]
    out = compute_yield([run("autopilot", t(9, 10))], [], [], NOW, 7, TZ, skips)
    by = {a.agent: a for a in out.agents}
    assert by["autopilot"].skipped_ticks == 3 and by["autopilot"].runs == 1
    assert by["ideas"].skipped_ticks == 1 and by["ideas"].runs == 0


def test_no_skips_gives_zero() -> None:
    out = compute_yield([run("autopilot", t(9, 10))], [], [], NOW, 7, TZ)
    assert out.agents[0].skipped_ticks == 0
