from datetime import date, timedelta
from typing import Any

from homeserver.forecast_skill import compute_skill

START = date(2026, 10, 1)


def _hours(day: date, temp: float, precip: float, wind: float) -> list[dict[str, Any]]:
    return [
        {
            "time": f"{day.isoformat()}T{h:02d}:00",
            "temp_c": temp,
            "precip_mm": precip / 24,
            "wind_kmh": wind,
        }
        for h in range(24)
    ]


def _case(
    n: int, errors: dict[str, tuple[float, float, float]]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """n days; errors[model] = (temp, wind offset, rain mm/day). Observed: 10, 5, 0 mm."""
    snaps: list[dict[str, Any]] = []
    obs: dict[str, Any] = {}
    for i in range(n):
        day = START + timedelta(days=i)
        for h in _hours(day, 10.0, 0.0, 5.0):
            obs[h["time"]] = h
        for model, (dt, dw, rain) in errors.items():
            snaps.append(
                {
                    "day": day.isoformat(),
                    "model": model,
                    "hours": _hours(day, 10.0 + dt, rain, 5.0 + dw),
                }
            )
    return snaps, obs


def test_metrics_and_best_model_per_variable() -> None:
    snaps, obs = _case(21, {"a": (1.0, 4.0, 0.0), "b": (3.0, 2.0, 5.0)})
    skill = compute_skill(snaps, obs)
    assert skill.enough_data and skill.days == 21
    by = {v.variable: v for v in skill.variables}
    assert by["temperature"].scores == {"a": 1.0, "b": 3.0}
    assert by["temperature"].best == ["a"]
    assert by["wind"].scores == {"a": 4.0, "b": 2.0} and by["wind"].best == ["b"]
    assert by["rain"].scores == {"a": 1.0, "b": 0.0} and by["rain"].best == ["a"]


def test_fewer_than_21_days_is_not_enough_data() -> None:
    snaps, obs = _case(20, {"a": (1.0, 1.0, 0.0), "b": (2.0, 2.0, 0.0)})
    skill = compute_skill(snaps, obs)
    assert not skill.enough_data and skill.days == 20
    assert "not enough data yet" in skill.message
    assert all(v.best == [] for v in skill.variables)


def test_ties_are_reported_as_such() -> None:
    snaps, obs = _case(21, {"a": (1.0, 1.0, 0.0), "b": (-1.0, 3.0, 0.0)})
    by = {v.variable: v for v in compute_skill(snaps, obs).variables}
    assert by["temperature"].best == ["a", "b"]
    assert by["rain"].best == ["a", "b"]
    assert by["wind"].best == ["a"]


def test_unobserved_days_are_skipped_and_models_compared_on_common_days() -> None:
    snaps, obs = _case(22, {"a": (1.0, 1.0, 0.0), "b": (2.0, 2.0, 0.0)})
    snaps = [s for s in snaps if not (s["model"] == "b" and s["day"] == "2026-10-03")]
    last = (START + timedelta(days=21)).isoformat()
    obs = {k: v for k, v in obs.items() if not k.startswith(last)}
    skill = compute_skill(snaps, obs)
    assert skill.days == 20 and not skill.enough_data


def test_no_data() -> None:
    skill = compute_skill([], {})
    assert not skill.enough_data and skill.days == 0 and skill.variables == []


def test_best_days_counts_days_each_model_was_among_the_best() -> None:
    snaps, obs = _case(21, {"a": (1.0, 4.0, 0.0), "b": (3.0, 2.0, 5.0)})
    by = {v.variable: v for v in compute_skill(snaps, obs).variables}
    assert by["temperature"].best_days == {"a": 21, "b": 0}
    assert by["wind"].best_days == {"a": 0, "b": 21}
    assert by["rain"].best_days == {"a": 21, "b": 0}


def test_skip_days_leave_snapshot_days_out() -> None:
    from homeserver.forecast_skill import compute_skill

    obs = {
        f"2026-11-0{d}T{h:02d}:00": {"temp_c": 5.0, "precip_mm": 0.0, "wind_kmh": 3.0}
        for d in (1, 2)
        for h in range(24)
    }
    snaps = [
        {
            "day": f"2026-11-0{d}",
            "model": "m",
            "hours": [
                {
                    "time": f"2026-11-0{d}T{h:02d}:00",
                    "temp_c": 5.0,
                    "precip_mm": 0.0,
                    "wind_kmh": 3.0,
                }
                for h in range(24)
            ],
        }
        for d in (1, 2)
    ]
    assert compute_skill(snaps, obs, min_days=1).days == 2
    assert compute_skill(snaps, obs, min_days=1, skip_days={"2026-11-02"}).days == 1
