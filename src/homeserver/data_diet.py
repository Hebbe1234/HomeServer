"""Data diet: a pure growth forecast over the weekly table-size samples.

Linear least-squares fits over the daily totals. The forecast says how big the database and the
nightly dump get by a horizon, about how long a restore then takes, and which three
high-frequency tables or sources grow the most. Fewer than three samples is "not enough data".
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from homeserver.sources.base import Record
from homeserver.store.repo import Repository

MIN_SAMPLES = 3
HORIZON_DAYS = 90
RESTORE_FACTOR = 2.0  # a restore replays the dump and rebuilds every index: slower than the dump
RESTORE_ALERT_MINUTES = 10.0
BAND_SIGMAS = 2.0
HIGH_FREQUENCY_ROWS_PER_DAY = 1.0  # more than a row a day on average
NOT_ENOUGH = "not enough data"
NOT_TABLES = {"records", "alembic_version"}  # `records` is broken down per source instead

DB_KIND = "db_size_sample"
SOURCE_KIND = "records_source_sample"
BACKUP_KIND = "backup_size_sample"
SOURCE = "data_diet"


@dataclass(frozen=True)
class Fit:
    slope_per_day: float
    intercept: float  # value at x = 0 (the first sample day)
    sigma: float  # residual standard deviation

    def at(self, day: float) -> float:
        return self.intercept + self.slope_per_day * day


def fit_line(points: Sequence[tuple[float, float]]) -> Fit | None:
    """Least-squares line through (day, value); None below MIN_SAMPLES or without time spread."""
    n = len(points)
    if n < MIN_SAMPLES:
        return None
    mx = sum(x for x, _ in points) / n
    my = sum(y for _, y in points) / n
    var = sum((x - mx) ** 2 for x, _ in points)
    if var == 0:
        return None
    slope = sum((x - mx) * (y - my) for x, y in points) / var
    intercept = my - slope * mx
    resid = sum((y - (intercept + slope * x)) ** 2 for x, y in points)
    sigma = math.sqrt(resid / (n - 2)) if n > 2 else 0.0
    return Fit(slope, intercept, sigma)


@dataclass(frozen=True)
class Heavy:
    kind: str  # "table" or "source"
    name: str
    bytes_per_day: float
    rows_per_day: float


@dataclass(frozen=True)
class DataDiet:
    enough_data: bool
    message: str
    samples: int = 0
    db_bytes: int | None = None
    db_bytes_per_day: float | None = None
    horizon_days: int = HORIZON_DAYS
    horizon_month: str | None = None
    db_bytes_at_horizon: int | None = None
    band_low: int | None = None
    band_high: int | None = None
    backup_bytes_at_horizon: int | None = None
    restore_minutes_now: float | None = None
    restore_minutes_at_horizon: float | None = None
    days_to_restore_alert: float | None = None
    heaviest: list[Heavy] = field(default_factory=list)


def _gb(n: float) -> str:
    return f"{n / 1e9:.1f} GB"


def _by_day(records: list[Record], kind: str, value: str) -> dict[str, dict[str, float]]:
    """{name: {day: value}} from the sample records of one kind."""
    out: dict[str, dict[str, float]] = {}
    for r in records:
        if r.kind != kind:
            continue
        name = str(r.payload.get("table") or r.payload.get("source"))
        out.setdefault(name, {})[str(r.payload["day"])] = float(r.payload.get(value) or 0)
    return out


def _x(day: str, first: datetime) -> float:
    return (datetime.fromisoformat(day).date() - first.date()).days


def _heavy(
    per_name: dict[str, dict[str, float]],
    rows: dict[str, dict[str, float]],
    kind: str,
    first: datetime,
) -> list[Heavy]:
    out: list[Heavy] = []
    for name, series in per_name.items():
        if name in NOT_TABLES and kind == "table":
            continue
        b = fit_line([(_x(d, first), v) for d, v in series.items()])
        r = fit_line([(_x(d, first), v) for d, v in rows.get(name, {}).items()])
        if b is None or r is None:
            continue
        if b.slope_per_day > 0 and r.slope_per_day > HIGH_FREQUENCY_ROWS_PER_DAY:
            out.append(Heavy(kind, name, b.slope_per_day, r.slope_per_day))
    return out


def build_data_diet(
    db_samples: list[Record],
    source_samples: list[Record],
    backups: list[Record],
    now: datetime,
    horizon_days: int = HORIZON_DAYS,
) -> DataDiet:
    tables = _by_day(db_samples, DB_KIND, "total_bytes")
    days = sorted({d for series in tables.values() for d in series})
    if len(days) < MIN_SAMPLES:
        return DataDiet(False, NOT_ENOUGH, samples=len(days))
    first = datetime.fromisoformat(days[0])
    totals = [(_x(d, first), sum(s.get(d, 0.0) for s in tables.values())) for d in days]
    fit = fit_line(totals)
    if fit is None:
        return DataDiet(False, NOT_ENOUGH, samples=len(days))
    today = _x(now.date().isoformat(), first)
    at_horizon = today + horizon_days
    db_now = max(0.0, fit.at(today))
    db_future = max(db_now, fit.at(at_horizon)) if fit.slope_per_day >= 0 else db_now
    band = BAND_SIGMAS * fit.sigma
    horizon_month = (now + timedelta(days=horizon_days)).strftime("%B %Y")
    heaviest = sorted(
        _heavy(tables, _by_day(db_samples, DB_KIND, "live_rows"), "table", first)
        + _heavy(
            _by_day(source_samples, SOURCE_KIND, "payload_bytes"),
            _by_day(source_samples, SOURCE_KIND, "rows"),
            "source",
            first,
        ),
        key=lambda h: -h.bytes_per_day,
    )[:3]
    dumps = sorted((b for b in backups if b.kind == BACKUP_KIND), key=lambda b: b.observed_at)
    backup_future: float | None = None
    restore_now: float | None = None
    restore_future: float | None = None
    to_alert: float | None = None
    if dumps:
        last = dumps[-1].payload
        dump_bytes, seconds = float(last["dump_bytes"]), float(last["seconds"])
        dump_fit = fit_line(
            [
                (_x(b.observed_at.date().isoformat(), first), float(b.payload["dump_bytes"]))
                for b in dumps
            ]
        )
        if dump_fit is not None and dump_fit.slope_per_day > 0:
            backup_future = max(dump_bytes, dump_fit.at(at_horizon))
        elif db_now > 0:
            backup_future = dump_bytes * db_future / db_now  # scale by the database growth
        else:
            backup_future = dump_bytes
        restore_now = seconds / 60 * RESTORE_FACTOR
        restore_future = restore_now * backup_future / dump_bytes if dump_bytes > 0 else None
        if restore_now >= RESTORE_ALERT_MINUTES:
            to_alert = 0.0
        elif restore_future is not None and restore_future > restore_now:
            to_alert = (
                (RESTORE_ALERT_MINUTES - restore_now)
                / (restore_future - restore_now)
                * horizon_days
            )
            if to_alert > horizon_days * 10:
                to_alert = None
    message = f"database grows to {_gb(db_future)} by {horizon_month}"
    if backup_future is not None and restore_future is not None:
        message = (
            f"backup grows to {_gb(backup_future)} by {horizon_month}, "
            f"restore takes about {restore_future:.0f} minutes"
        )
    return DataDiet(
        True,
        message,
        samples=len(days),
        db_bytes=round(db_now),
        db_bytes_per_day=fit.slope_per_day,
        horizon_days=horizon_days,
        horizon_month=horizon_month,
        db_bytes_at_horizon=round(db_future),
        band_low=round(max(0.0, db_future - band)),
        band_high=round(db_future + band),
        backup_bytes_at_horizon=None if backup_future is None else round(backup_future),
        restore_minutes_now=None if restore_now is None else round(restore_now, 1),
        restore_minutes_at_horizon=None if restore_future is None else round(restore_future, 1),
        days_to_restore_alert=None if to_alert is None else round(to_alert, 1),
        heaviest=heaviest,
    )


def get_data_diet(repo: Repository, now: datetime) -> DataDiet:
    since = now - timedelta(days=365)
    return build_data_diet(
        repo.list_records(SOURCE, DB_KIND, since=since),
        repo.list_records(SOURCE, SOURCE_KIND, since=since),
        repo.list_records(SOURCE, BACKUP_KIND, since=since),
        now,
    )
