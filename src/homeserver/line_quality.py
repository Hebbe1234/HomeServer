"""Line quality rules (pure): evening congestion, the outage list and a one-line verdict.

Input is the `probe` records (one per target per minute, raw) and the `hourly` rollups of older
probes (see sources/line/rollup.py). Congestion works on hourly figures from both; outages need
the per-minute sequence, so they only come from raw probes.

* Evening congestion: for each local day and hour the median latency of the HTTPS target is
  compared with the median of that day's other hours; an hour at 2x or more (and at least
  10 ms above) is slow that day. An hour of the day that is slow on at least 5 days is reported,
  neighbouring hours are merged into one window.
* Outage: 3 or more consecutive failed probes of one target (a gap in the data ends the streak).
  Overlapping streaks of different targets are one outage. It is local when the router target
  failed during it, else the ISP's.
* Download: with the paid speed known, the median of the nightly downloads under 70% of it
  (at least 3 successful nights) is a finding.
* Verdict: one line about the findings, None when the line is fine.
"""

import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from homeserver.sources.base import Record
from homeserver.sources.line.rollup import rollup_hours

CONGESTION_TARGET = "https"
SLOW_FACTOR = 2.0
MIN_DELTA_MS = 10.0
MIN_SAMPLES = 10  # probes in an hour for its median to count
MIN_OTHER_HOURS = 6  # hours with data in the rest of the day
MIN_DAYS = 5
OUTAGE_PROBES = 3
MAX_GAP = timedelta(minutes=3)  # larger gaps between probes of a target end a failure streak
MIN_DOWNLOADS = 3
PAID_SHARE = 0.7
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

OutageKind = Literal["isp", "local"]


@dataclass(frozen=True)
class HourStat:
    target: str
    hour: datetime  # start of the hour, UTC
    count: int
    failures: int
    median_ms: float | None


@dataclass(frozen=True)
class CongestionWindow:
    start_hour: int  # local hour of day, inclusive
    end_hour: int  # exclusive
    weekdays: tuple[int, ...]  # Monday = 0
    days: int  # days on which the window was slow


@dataclass(frozen=True)
class Outage:
    start: datetime
    end: datetime  # time of the last failed probe
    probes: int  # longest run of failed probes
    targets: tuple[str, ...]
    kind: OutageKind

    @property
    def minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60) + 1


@dataclass(frozen=True)
class Assessment:
    congestion: list[CongestionWindow]
    outages: list[Outage]
    verdict: str | None
    download: str | None = None  # the slow-download finding, already part of the verdict


def hour_stats(probes: list[Record], hourly: list[Record]) -> list[HourStat]:
    """Hourly figures from raw probes and rollups together (a rollup wins for the same hour)."""
    stats: dict[tuple[str, datetime], HourStat] = {}
    for r in [*rollup_hours(probes), *hourly]:
        p = r.payload
        target, hour = p.get("target"), p.get("hour")
        if not isinstance(target, str) or not isinstance(hour, str):
            continue
        median = p.get("median_ms")
        start = datetime.fromisoformat(hour)
        stats[(target, start)] = HourStat(
            target,
            start,
            int(p.get("count", 0)),
            int(p.get("failures", 0)),
            float(median) if median is not None else None,
        )
    return sorted(stats.values(), key=lambda s: (s.target, s.hour))


def find_congestion(stats: list[HourStat], tz: ZoneInfo) -> list[CongestionWindow]:
    by_day: dict[date, dict[int, float]] = defaultdict(dict)
    for s in stats:
        if s.target != CONGESTION_TARGET or s.median_ms is None or s.count < MIN_SAMPLES:
            continue
        local = s.hour.astimezone(tz)
        by_day[local.date()][local.hour] = s.median_ms
    slow_days: dict[int, list[date]] = defaultdict(list)  # local hour -> dates it was slow
    for day, hours in by_day.items():
        for hour, median in hours.items():
            others = [m for h, m in hours.items() if h != hour]
            if len(others) < MIN_OTHER_HOURS:
                continue
            rest = statistics.median(others)
            if median >= SLOW_FACTOR * rest and median - rest >= MIN_DELTA_MS:
                slow_days[hour].append(day)
    flagged = sorted(h for h, days in slow_days.items() if len(days) >= MIN_DAYS)
    groups: list[list[int]] = []
    for hour in flagged:
        if groups and hour == groups[-1][-1] + 1:
            groups[-1].append(hour)
        else:
            groups.append([hour])
    windows = []
    for group in groups:
        dates = {d for h in group for d in slow_days[h]}
        weekdays = tuple(sorted({d.weekday() for d in dates}))
        windows.append(CongestionWindow(group[0], group[-1] + 1, weekdays, len(dates)))
    return windows


def _streaks(rows: list[Record]) -> list[tuple[datetime, datetime, int]]:
    """(first, last, probes) of each run of 3+ failed probes."""
    out: list[tuple[datetime, datetime, int]] = []
    run: list[datetime] = []
    prev: datetime | None = None
    for r in sorted(rows, key=lambda r: r.observed_at):
        at = r.observed_at
        if prev is not None and at - prev > MAX_GAP:
            run = []
        prev = at
        if r.payload.get("ok"):
            run = []
            continue
        run.append(at)
        if len(run) == OUTAGE_PROBES:
            out.append((run[0], at, len(run)))
        elif len(run) > OUTAGE_PROBES:
            out[-1] = (run[0], at, len(run))
    return out


@dataclass
class _Merged:
    start: datetime
    end: datetime
    probes: int
    targets: set[str]


def find_outages(probes: list[Record]) -> list[Outage]:
    by_target: dict[str, list[Record]] = defaultdict(list)
    for r in probes:
        target = r.payload.get("target")
        if isinstance(target, str):
            by_target[target].append(r)
    streaks = sorted(
        (first, last, n, target)
        for target, rows in by_target.items()
        for first, last, n in _streaks(rows)
    )
    merged: list[_Merged] = []
    for first, last, n, target in streaks:
        if merged and first <= merged[-1].end + timedelta(minutes=1):
            cur = merged[-1]
            cur.end = max(cur.end, last)
            cur.probes = max(cur.probes, n)
            cur.targets.add(target)
        else:
            merged.append(_Merged(first, last, n, {target}))
    router_failures = [
        r.observed_at for r in by_target.get("router", []) if not r.payload.get("ok")
    ]
    return [
        Outage(
            m.start,
            m.end,
            m.probes,
            tuple(sorted(m.targets)),
            "local"
            if "router" in m.targets or any(m.start <= t <= m.end for t in router_failures)
            else "isp",
        )
        for m in merged
    ]


def weekday_text(days: tuple[int, ...]) -> str:
    """Monday-numbered weekdays as "Tue-Fri" or "Mon, Wed"; runs of 3+ become ranges."""
    runs: list[list[int]] = []
    for d in sorted(set(days)):
        if runs and d == runs[-1][-1] + 1:
            runs[-1].append(d)
        else:
            runs.append([d])
    parts = []
    for run in runs:
        if len(run) >= 3:
            parts.append(f"{WEEKDAYS[run[0]]}-{WEEKDAYS[run[-1]]}")
        else:
            parts.extend(WEEKDAYS[d] for d in run)
    return ", ".join(parts)


def download_finding(downloads: list[Record], paid_mbit: float | None) -> str | None:
    """A sentence when the nightly downloads ran well under the paid speed, else None."""
    if paid_mbit is None:
        return None
    speeds = [
        float(r.payload["mbit_per_s"])
        for r in downloads
        if r.payload.get("ok") and r.payload.get("mbit_per_s") is not None
    ]
    if len(speeds) < MIN_DOWNLOADS:
        return None
    median = statistics.median(speeds)
    if median >= PAID_SHARE * paid_mbit:
        return None
    return (
        f"downloads ran at {median:.0f} of {paid_mbit:g} Mbit/s paid "
        f"(median of {len(speeds)} nights)"
    )


def _verdict(
    congestion: list[CongestionWindow],
    outages: list[Outage],
    tz: ZoneInfo,
    download: str | None = None,
) -> str | None:
    parts = [
        f"{weekday_text(w.weekdays)} {w.start_hour:02d}:00-{w.end_hour % 24:02d}:00 "
        f"your latency doubled {w.days} times"
        for w in congestion
    ]
    for kind, label in (("isp", "ISP"), ("local", "local")):
        found = [o for o in outages if o.kind == kind]
        if not found:
            continue
        longest = max(found, key=lambda o: o.minutes)
        days = ", ".join(dict.fromkeys(WEEKDAYS[o.start.astimezone(tz).weekday()] for o in found))
        count = len(found)
        parts.append(
            f"{count} {label} outage{'s' if count != 1 else ''}, "
            f"longest {longest.minutes} min ({days})"
        )
    if download:
        parts.append(download)
    if not parts:
        return None
    return "; ".join(parts)


def assess(
    probes: list[Record],
    hourly: list[Record],
    tz: ZoneInfo,
    downloads: list[Record] | None = None,
    paid_mbit: float | None = None,
) -> Assessment:
    """Findings and the verdict for the given records (the caller picks the period)."""
    congestion = find_congestion(hour_stats(probes, hourly), tz)
    outages = find_outages(probes)
    download = download_finding(downloads or [], paid_mbit)
    return Assessment(congestion, outages, _verdict(congestion, outages, tz, download), download)
