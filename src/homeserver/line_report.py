"""Line quality read side: the current picture (verdict, outages, congestion, last 24 h series),
the month export as markdown evidence for the ISP and the weekly review line.

The numbers come from `line_quality` (pure rules) over the `line` source's `probe` records (kept 7
days) and `hourly` rollups (kept 90 days).
"""

import statistics
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.line_quality import (
    Assessment,
    CongestionWindow,
    Outage,
    assess,
    weekday_text,
)
from homeserver.sources.base import Record
from homeserver.store.repo import Repository

SOURCE = "line"
WINDOW_DAYS = 7
SERIES_HOURS = 24
BUCKET_MINUTES = 15

Status = Literal["ok", "no_data", "disabled"]


@dataclass(frozen=True)
class SeriesPoint:
    at: datetime  # start of the 15-minute bucket, UTC
    target: str
    median_ms: float | None  # None when every probe in the bucket failed
    failures: int
    count: int


@dataclass(frozen=True)
class LineReport:
    status: Status
    verdict: str | None
    outages: list[Outage]
    congestion: list[CongestionWindow]
    series: list[SeriesPoint]


def series_points(probes: list[Record]) -> list[SeriesPoint]:
    """Probes grouped per target into 15-minute buckets, oldest first."""
    buckets: dict[tuple[str, datetime], list[Record]] = {}
    for r in probes:
        target = r.payload.get("target")
        if not isinstance(target, str):
            continue
        at = r.observed_at
        start = at.replace(minute=at.minute - at.minute % BUCKET_MINUTES, second=0, microsecond=0)
        buckets.setdefault((target, start), []).append(r)
    out = []
    for (target, start), rows in sorted(buckets.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        latencies = [
            float(r.payload["latency_ms"])
            for r in rows
            if r.payload.get("ok") and r.payload.get("latency_ms") is not None
        ]
        out.append(
            SeriesPoint(
                start,
                target,
                round(statistics.median(latencies), 2) if latencies else None,
                sum(1 for r in rows if not r.payload.get("ok")),
                len(rows),
            )
        )
    return out


def _load(
    repo: Repository, start: datetime, end: datetime
) -> tuple[list[Record], list[Record], list[Record]]:
    probes = repo.list_records_between(SOURCE, "probe", start, end)
    hourly = repo.list_records_between(SOURCE, "hourly", start, end)
    downloads = repo.list_records_between(SOURCE, "download", start, end)
    return probes, hourly, downloads


def get_line(repo: Repository, settings: Settings, clock: Clock) -> LineReport:
    if not settings.line_enabled:
        return LineReport("disabled", None, [], [], [])
    now = clock.now()
    probes, hourly, downloads = _load(
        repo, now - timedelta(days=WINDOW_DAYS), now + timedelta(minutes=1)
    )
    since = now - timedelta(hours=SERIES_HOURS)
    recent = [r for r in probes if r.observed_at >= since]
    if not recent:
        return LineReport("no_data", None, [], [], [])
    found: Assessment = assess(
        probes, hourly, ZoneInfo(settings.timezone), downloads, settings.line_paid_mbit
    )
    return LineReport("ok", found.verdict, found.outages, found.congestion, series_points(recent))


def line_review_line(repo: Repository, settings: Settings, week_start: date) -> str | None:
    """The verdict for the review week (Monday to Sunday); None when the line was fine."""
    tz = ZoneInfo(settings.timezone)
    start = datetime.combine(week_start, time.min, tzinfo=tz).astimezone(UTC)
    probes, hourly, downloads = _load(repo, start, start + timedelta(days=7))
    verdict = assess(probes, hourly, tz, downloads, settings.line_paid_mbit).verdict
    return f"Line: {verdict}" if verdict else None


def _month_bounds(month: str | None, settings: Settings, now: datetime) -> tuple[date, date]:
    tz = ZoneInfo(settings.timezone)
    first = date.fromisoformat(f"{month}-01") if month else now.astimezone(tz).date().replace(day=1)
    nxt = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    return first, nxt


def _local(at: datetime, tz: ZoneInfo) -> str:
    return at.astimezone(tz).strftime("%Y-%m-%d %H:%M")


def export_markdown(
    repo: Repository, settings: Settings, clock: Clock, month: str | None = None
) -> str:
    """The month as plain markdown: verdict, outages with timestamps, slow hours, failed hours."""
    tz = ZoneInfo(settings.timezone)
    first, nxt = _month_bounds(month, settings, clock.now())
    start = datetime.combine(first, time.min, tzinfo=tz).astimezone(UTC)
    end = datetime.combine(nxt, time.min, tzinfo=tz).astimezone(UTC)
    probes, hourly, downloads = _load(repo, start, end)
    found = assess(probes, hourly, tz, downloads, settings.line_paid_mbit)
    lines = [
        f"# Internet line quality, {first:%B %Y}",
        "",
        f"Measured from the home network every minute (TCP connect to the router, DNS lookup "
        f"and HTTPS request). Times are {settings.timezone}.",
        "",
        "## Summary",
        "",
        found.verdict or "No problems found in the measurements.",
        "",
        "## Outages",
        "",
    ]
    if found.outages:
        lines += [
            "| From | To | Minutes | Cause | Failed targets |",
            "| --- | --- | --- | --- | --- |",
        ]
        lines += [
            f"| {_local(o.start, tz)} | {_local(o.end, tz)} | {o.minutes} | "
            f"{'ISP (router reachable)' if o.kind == 'isp' else 'local (router failing)'} | "
            f"{', '.join(o.targets)} |"
            for o in found.outages
        ]
    else:
        lines.append("None recorded.")
    lines += ["", "## Slow evenings", ""]
    if found.congestion:
        lines += [
            f"- {weekday_text(w.weekdays)} {w.start_hour:02d}:00-{w.end_hour % 24:02d}:00: "
            f"latency at least doubled on {w.days} days"
            for w in found.congestion
        ]
    else:
        lines.append("None found.")
    failed = sorted(
        (r for r in hourly if r.payload.get("failures")), key=lambda r: r.payload["hour"]
    )
    lines += ["", "## Hours with failed probes (older data, rolled up)", ""]
    if failed:
        lines += [
            f"- {_local(datetime.fromisoformat(r.payload['hour']), tz)} {r.payload['target']}: "
            f"{r.payload['failures']} of {r.payload['count']} probes failed"
            for r in failed
        ]
    else:
        lines.append("None.")
    speeds = sorted((r for r in downloads if r.payload.get("ok")), key=lambda r: r.observed_at)
    if speeds:
        paid = f" (paid: {settings.line_paid_mbit:g} Mbit/s)" if settings.line_paid_mbit else ""
        lines += ["", f"## Nightly download test{paid}", ""]
        lines += [
            f"- {_local(r.observed_at, tz)}: {r.payload['mbit_per_s']} Mbit/s "
            f"({r.payload['seconds']} s)"
            for r in speeds
        ]
    return "\n".join(lines) + "\n"
