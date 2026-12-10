from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.line_quality import (
    Outage,
    assess,
    find_congestion,
    find_outages,
    hour_stats,
    weekday_text,
)
from homeserver.sources.base import Record

TZ = ZoneInfo("Europe/Copenhagen")
# Monday 2026-12-07 00:00 UTC; December is UTC+1 in Copenhagen
MON = datetime(2026, 12, 7, 0, 0, tzinfo=UTC)


def probe(target: str, at: datetime, latency: float | None) -> Record:
    return Record(
        "line",
        "probe",
        f"{target}@{at.isoformat()}",
        {"target": target, "ok": latency is not None, "latency_ms": latency, "at": at.isoformat()},
        at,
    )


def hourly(target: str, hour: datetime, median: float | None, count: int = 60, failures: int = 0):
    return Record(
        "line",
        "hourly",
        f"{target}@{hour.isoformat()}",
        {
            "target": target,
            "hour": hour.isoformat(),
            "count": count,
            "failures": failures,
            "median_ms": median,
            "p95_ms": median,
        },
        hour,
    )


def day_hourlies(day: int, slow_local_hours: range = range(0), factor: float = 3.0):
    """Hourly https records for one day (UTC day offset from MON); local = UTC+1."""
    out = []
    for h in range(24):
        local_hour = (h + 1) % 24
        median = 20.0 * factor if local_hour in slow_local_hours else 20.0
        out.append(hourly("https", MON + timedelta(days=day, hours=h), median))
    return out


def test_evening_slowdown_on_five_days_is_found() -> None:
    rows = []
    for d in range(7):
        rows += day_hourlies(d, range(19, 22) if d < 5 else range(0))
    found = find_congestion(hour_stats([], rows), TZ)
    assert len(found) == 1
    w = found[0]
    assert (w.start_hour, w.end_hour) == (19, 22)
    assert w.weekdays == (0, 1, 2, 3, 4)
    assert w.days == 5


def test_four_days_is_not_enough_and_boundary_factor() -> None:
    four = [r for d in range(7) for r in day_hourlies(d, range(19, 22) if d < 4 else range(0))]
    assert find_congestion(hour_stats([], four), TZ) == []
    just_under = [r for d in range(7) for r in day_hourlies(d, range(19, 22), factor=1.9)]
    assert find_congestion(hour_stats([], just_under), TZ) == []
    exactly_two = [r for d in range(7) for r in day_hourlies(d, range(19, 22), factor=2.0)]
    assert len(find_congestion(hour_stats([], exactly_two), TZ)) == 1


def test_tiny_absolute_differences_are_ignored() -> None:
    rows = []
    for d in range(7):
        for h in range(24):
            local_hour = (h + 1) % 24
            rows.append(
                hourly("https", MON + timedelta(days=d, hours=h), 4.0 if local_hour == 20 else 1.0)
            )
    assert find_congestion(hour_stats([], rows), TZ) == []


def test_raw_probes_and_hourly_rollups_are_understood_together() -> None:
    rows = []
    for d in range(7):
        rows += day_hourlies(d, range(19, 22))
    # replace the first day's evening hours by raw probes at the same latencies
    first = [r for r in rows if r.observed_at < MON + timedelta(days=1)]
    rest = [r for r in rows if r.observed_at >= MON + timedelta(days=1)]
    raw = []
    for r in first:
        for m in range(0, 60, 5):
            raw.append(probe("https", r.observed_at + timedelta(minutes=m), r.payload["median_ms"]))
    assert find_congestion(hour_stats(raw, rest), TZ) == find_congestion(hour_stats([], rows), TZ)


def minutes(start: datetime, n: int) -> list[datetime]:
    return [start + timedelta(minutes=i) for i in range(n)]


def run_probes(start: datetime, n: int, router: list[bool], dns: list[bool], https: list[bool]):
    out = []
    for i, at in enumerate(minutes(start, n)):
        out.append(probe("router", at, 1.0 if router[i] else None))
        out.append(probe("dns", at, 10.0 if dns[i] else None))
        out.append(probe("https", at, 30.0 if https[i] else None))
    return out


def test_five_minute_isp_outage_is_found_exactly() -> None:
    start = MON + timedelta(hours=10)
    n = 30
    bad = [10 <= i < 15 for i in range(n)]
    ok = [True] * n
    rows = run_probes(start, n, ok, [not b for b in bad], [not b for b in bad])
    outages = find_outages(rows)
    assert outages == [
        Outage(
            start=start + timedelta(minutes=10),
            end=start + timedelta(minutes=14),
            probes=5,
            targets=("dns", "https"),
            kind="isp",
        )
    ]
    assert outages[0].minutes == 5


def test_router_failing_means_local() -> None:
    start = MON + timedelta(hours=10)
    n = 20
    bad = [5 <= i < 10 for i in range(n)]
    rows = run_probes(start, n, [not b for b in bad], [not b for b in bad], [not b for b in bad])
    (outage,) = find_outages(rows)
    assert outage.kind == "local" and "router" in outage.targets


def test_two_failures_are_not_an_outage_three_are() -> None:
    start = MON + timedelta(hours=10)
    n = 10
    two = [not (3 <= i < 5) for i in range(n)]
    ok = [True] * n
    assert find_outages(run_probes(start, n, ok, ok, two)) == []
    three = [not (3 <= i < 6) for i in range(n)]
    (o,) = find_outages(run_probes(start, n, ok, ok, three))
    assert o.targets == ("https",) and o.kind == "isp" and o.probes == 3


def test_a_gap_in_the_data_does_not_extend_an_outage() -> None:
    start = MON + timedelta(hours=10)
    rows = [probe("https", start + timedelta(minutes=i), None) for i in range(2)]
    rows += [probe("https", start + timedelta(minutes=60 + i), None) for i in range(2)]
    assert find_outages(rows) == []


def test_clean_data_gives_no_verdict() -> None:
    rows = []
    for d in range(7):
        rows += day_hourlies(d)
    ok = [True] * 30
    probes = run_probes(MON + timedelta(days=6), 30, ok, ok, ok)
    result = assess(probes, rows, TZ)
    assert result.verdict is None and result.congestion == [] and result.outages == []


def test_verdict_names_window_and_outages() -> None:
    rows = []
    for d in range(7):
        rows += day_hourlies(d, range(19, 22) if d < 5 else range(0))
    ok = [True] * 30
    bad = [not (10 <= i < 15) for i in range(30)]
    probes = run_probes(MON + timedelta(days=6, hours=10), 30, ok, bad, bad)
    result = assess(probes, rows, TZ)
    assert result.verdict is not None
    assert "Mon-Fri 19:00-22:00 your latency doubled 5 times" in result.verdict
    assert "1 ISP outage" in result.verdict and "5 min" in result.verdict
    assert "Sun" in result.verdict


def test_weekday_text() -> None:
    assert weekday_text((1, 2, 3, 4)) == "Tue-Fri"
    assert weekday_text((0, 2)) == "Mon, Wed"
    assert weekday_text((0, 1)) == "Mon, Tue"
    assert weekday_text((0, 1, 2, 4, 5, 6)) == "Mon-Wed, Fri-Sun"
