"""Is a forecast day unusual for the time of year? Compared with the stored climate base years."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.repo import Repository

WINDOW_DAYS = 7  # compare with the same calendar day +/- this many days, in every base year
LOW_PERCENTILE = 3.0
HIGH_PERCENTILE = 97.0
MIN_MARGIN_C = 2.0  # beyond the percentile AND this far from the window median
MIN_SAMPLES = 100  # fewer window values than this (about 7 years) is no basis for a verdict
MIN_FORECAST_HOURS = 12  # a day with fewer forecast hours has no trustworthy mean
MAX_DAYS = 3  # the stored forecast covers 48 h

ClimateDay = tuple[date, float | None]


@dataclass(frozen=True)
class Unusual:
    day: date
    direction: str  # "cold" or "warm"
    temp_c: float
    median_c: float
    phrase: str


def percentile(values: Sequence[float], p: float) -> float:
    """Linear-interpolated percentile (0-100) of `values`; they need not be sorted."""
    if not values:
        raise ValueError("percentile of no values")
    ordered = sorted(values)
    pos = (len(ordered) - 1) * p / 100.0
    lower = int(pos)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (pos - lower)


def _slot(d: date) -> int:
    """Day of a non-leap year (1-365); 29 February counts as 28 February."""
    return date(2001, d.month, min(d.day, 28) if d.month == 2 else d.day).timetuple().tm_yday


def _in_window(candidate: date, target: date) -> bool:
    gap = abs(_slot(candidate) - _slot(target))
    return min(gap, 365 - gap) <= WINDOW_DAYS


def _phrase(day: date, value: float, cold: bool, history: Iterable[ClimateDay]) -> str:
    adjective = "Coldest" if cold else "Warmest"
    label = f"{day.day} {day.strftime('%B')}"
    same_day = [
        (d.year, t)
        for d, t in history
        if t is not None and d.month == day.month and d.day == day.day
    ]
    as_extreme = [y for y, t in same_day if (t <= value if cold else t >= value)]
    if as_extreme:
        return f"{adjective} {label} since {max(as_extreme)}"
    if same_day:
        return f"{adjective} {label} since records began in {min(y for y, _ in same_day)}"
    return f"{adjective} {label} on record"


def unusual(day: date, forecast_value: float, history: Sequence[ClimateDay]) -> Unusual | None:
    """A verdict when the day's mean temperature is far outside the +/-7 day window of the
    base years (below the 3rd or above the 97th percentile and at least 2 degrees from the
    window median); None for ordinary days or when there is too little history."""
    window = [t for d, t in history if t is not None and _in_window(d, day)]
    if len(window) < MIN_SAMPLES:
        return None
    median = percentile(window, 50)
    cold = forecast_value < percentile(window, LOW_PERCENTILE)
    warm = forecast_value > percentile(window, HIGH_PERCENTILE)
    if not (cold or warm) or abs(forecast_value - median) < MIN_MARGIN_C:
        return None
    return Unusual(
        day=day,
        direction="cold" if cold else "warm",
        temp_c=round(forecast_value, 1),
        median_c=round(median, 1),
        phrase=_phrase(day, forecast_value, cold, history),
    )


def _forecast_means(repo: Repository, now: datetime, tz: ZoneInfo) -> dict[date, float]:
    """Mean forecast temperature per local day from the latest stored best-match snapshot."""
    records = [
        r
        for r in repo.list_records(
            "weather_forecast", "forecast_snapshot", now - timedelta(hours=36)
        )
        if r.payload.get("model") == "best_match"
    ]
    if not records:
        return {}
    by_day: dict[date, list[float]] = {}
    for row in max(records, key=lambda r: r.observed_at).payload.get("hours", []):
        try:
            at = datetime.fromisoformat(row["time"]).replace(tzinfo=UTC).astimezone(tz)
            by_day.setdefault(at.date(), []).append(float(row["temp_c"]))
        except (KeyError, TypeError, ValueError):
            continue
    return {d: sum(v) / len(v) for d, v in by_day.items() if len(v) >= MIN_FORECAST_HOURS}


def get_unusual(
    repo: Repository, settings: Settings, clock: Clock, days: int = MAX_DAYS
) -> list[Unusual]:
    """Unusual days among today and the next `days - 1` days of the stored forecast."""
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    today = now.astimezone(tz).date()
    means = _forecast_means(repo, now, tz)
    wanted = [today + timedelta(days=i) for i in range(days) if today + timedelta(days=i) in means]
    if not wanted or repo.climate_coverage() is None:
        return []
    history = [(d, t) for d, t, _ in repo.list_climate_days(date(1900, 1, 1), date(2100, 1, 1))]
    hits = (unusual(d, means[d], history) for d in wanted)
    return [h for h in hits if h is not None]


MIN_OBSERVATIONS = 6  # observations a past day needs before its mean counts


def review_unusual_line(day_temps: dict[date, float], history: Sequence[ClimateDay]) -> str | None:
    """'Most unusual day: ...' for the day (of the given observed daily means) furthest from the
    climate normal; None when no day was unusual."""
    hits = [h for d, t in sorted(day_temps.items()) if (h := unusual(d, t, history)) is not None]
    if not hits:
        return None
    top = max(hits, key=lambda h: abs(h.temp_c - h.median_c))
    when = f"{top.day:%a} {top.day.day} {top.day:%B}"
    return f"Most unusual day: {when}, {top.temp_c:.1f} C: {top.phrase}"


def observed_unusual_line(
    repo: Repository, settings: Settings, observations: Iterable[tuple[datetime, float]]
) -> str | None:
    """The review row for observed (time, temperature) pairs of one week."""
    tz = ZoneInfo(settings.timezone)
    by_day: dict[date, list[float]] = {}
    for at, temp in observations:
        by_day.setdefault(at.astimezone(tz).date(), []).append(temp)
    means = {d: sum(v) / len(v) for d, v in by_day.items() if len(v) >= MIN_OBSERVATIONS}
    if not means or repo.climate_coverage() is None:
        return None
    history = [(d, t) for d, t, _ in repo.list_climate_days(date(1900, 1, 1), date(2100, 1, 1))]
    return review_unusual_line(means, history)
