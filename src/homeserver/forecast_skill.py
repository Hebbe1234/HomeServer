"""Forecast report card: how well each weather model predicted what was later measured.

Input: the daily `forecast_snapshot` records and the `observed_hours` records (ERA5) of the
`weather_forecast` source. A snapshot day is verified over its first 24 forecast hours (needs every
hour observed): mean absolute error for temperature and wind, and for rain whether the 24 h total
reached RAIN_MM as observed (a hit when forecast and observation agree on yes/no). Models are
compared only on days every compared model has a verdict, so a model that missed a day is not
punished or favoured. The best model per variable is named once MIN_DAYS such days exist.
"""

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.gaps import incomplete_days, incomplete_note
from homeserver.store.repo import Repository

SOURCE = "weather_forecast"
RAIN_MM = 2.0
MIN_DAYS = 21
WINDOW_HOURS = 24
VARIABLES = ("temperature", "wind", "rain")
_ROUND = 2


@dataclass(frozen=True)
class VariableSkill:
    variable: str
    metric: str  # "mae" (lower is better) or "hit_rate" (higher is better)
    scores: dict[str, float]  # per model
    best: list[str] = field(default_factory=list)  # more than one entry means a tie
    # Days each model was among the best of that day (ties count for every tied model).
    best_days: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class ForecastSkill:
    enough_data: bool
    days: int
    days_needed: int
    models: list[str]
    message: str
    variables: list[VariableSkill]
    note: str | None = None  # e.g. "2 days of weather_forecast data are incomplete and left out"


def _verify_day(
    snapshot: Mapping[str, Any], observed: Mapping[str, Mapping[str, float | None]]
) -> dict[str, float] | None:
    """Verdict for one model's snapshot, or None if its first 24 hours are not all observed."""
    hours = snapshot.get("hours", [])[:WINDOW_HOURS]
    if len(hours) < WINDOW_HOURS:
        return None
    temp_err: list[float] = []
    wind_err: list[float] = []
    fc_rain = obs_rain = 0.0
    for h in hours:
        obs = observed.get(h["time"])
        if obs is None or any(obs.get(k) is None for k in ("temp_c", "precip_mm", "wind_kmh")):
            return None
        if any(h.get(k) is None for k in ("temp_c", "precip_mm", "wind_kmh")):
            return None
        temp_err.append(abs(h["temp_c"] - float(obs["temp_c"] or 0.0)))
        wind_err.append(abs(h["wind_kmh"] - float(obs["wind_kmh"] or 0.0)))
        fc_rain += h["precip_mm"]
        obs_rain += float(obs["precip_mm"] or 0.0)
    return {
        "temperature": sum(temp_err) / len(temp_err),
        "wind": sum(wind_err) / len(wind_err),
        "rain": 1.0 if (fc_rain >= RAIN_MM) == (obs_rain >= RAIN_MM) else 0.0,
    }


def compute_skill(
    snapshots: Iterable[Mapping[str, Any]],
    observed: Mapping[str, Mapping[str, float | None]],
    min_days: int = MIN_DAYS,
    skip_days: Collection[str] = (),
) -> ForecastSkill:
    """`snapshots` are snapshot payloads ({day, model, hours}); `observed` maps hour -> values.

    Snapshot days in `skip_days` (ISO dates the source was not fully collected) are left out.
    """
    verdicts: dict[str, dict[str, dict[str, float]]] = {}  # model -> day -> variable -> value
    for snap in snapshots:
        if snap.get("day") in skip_days:
            continue
        verdict = _verify_day(snap, observed)
        if verdict is not None:
            verdicts.setdefault(snap["model"], {})[snap["day"]] = verdict
    models = sorted(verdicts)
    common = set.intersection(*(set(d) for d in verdicts.values())) if verdicts else set()
    days = len(common)
    if not models or days == 0:
        return ForecastSkill(
            False, 0, min_days, models, "not enough data yet: no verified forecast days", []
        )
    variables: list[VariableSkill] = []
    for var in VARIABLES:
        scores = {m: round(sum(verdicts[m][d][var] for d in common) / days, _ROUND) for m in models}
        lower_better = var != "rain"
        target = min(scores.values()) if lower_better else max(scores.values())
        best = sorted(m for m, s in scores.items() if s == target)
        pick = min if lower_better else max
        best_days = dict.fromkeys(models, 0)
        for d in common:
            top = pick(verdicts[m][d][var] for m in models)
            for m in models:
                best_days[m] += verdicts[m][d][var] == top
        variables.append(
            VariableSkill(var, "mae" if lower_better else "hit_rate", scores, best, best_days)
        )
    if days < min_days:
        return ForecastSkill(
            False,
            days,
            min_days,
            models,
            f"not enough data yet: {days} of {min_days} verified days",
            [VariableSkill(v.variable, v.metric, v.scores, [], v.best_days) for v in variables],
        )
    return ForecastSkill(True, days, min_days, models, "ok", variables)


def get_forecast_skill(
    repo: Repository, settings: Settings | None = None, clock: Clock | None = None
) -> ForecastSkill:
    """Report card over the stored days; with settings and clock, days on which the forecast
    source was missing or partly collected are left out (and named in `note`)."""
    snapshots = [r.payload for r in repo.list_records(SOURCE, "forecast_snapshot")]
    observed: dict[str, dict[str, float | None]] = {}
    for rec in repo.list_records(SOURCE, "observed_hours"):
        for h in rec.payload.get("hours", []):
            observed[h["time"]] = h
    bad: set[str] = set()
    if settings is not None and clock is not None and snapshots:
        days = sorted(str(s["day"]) for s in snapshots if "day" in s)
        today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
        first = date.fromisoformat(days[0]) if days else today
        found = incomplete_days(repo, settings, clock, SOURCE, first, today)
        bad = {d.isoformat() for d in found}
    skill = compute_skill(snapshots, observed, skip_days=bad)
    return replace(skill, note=incomplete_note(SOURCE, len(bad)))
