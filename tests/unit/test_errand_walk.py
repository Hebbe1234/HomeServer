import math
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from homeserver.away import AwayWindow
from homeserver.errand_walk import (
    ErrandWalk,
    errand_walk,
    errand_walk_text,
    haversine_km,
    step_deficit,
    walking_km,
)
from homeserver.fresh_air import ForecastHour
from homeserver.library_branches import BRANCHES, find_branch
from homeserver.queries import EventResult, LoanResult, ReservationResult

TZ = ZoneInfo("Europe/Copenhagen")
HOME = (57.0488, 9.9217)  # near the central library
FAR_HOME = (56.5, 9.0)


def local(day: int, hour: int) -> datetime:
    return datetime(2026, 11, day, hour, tzinfo=TZ).astimezone(UTC)


NOW = local(25, 10)  # Wednesday 10:00


def hours(first: datetime, count: int, rain: float = 0.0) -> list[ForecastHour]:
    return [ForecastHour(first + timedelta(hours=i), 6.0, rain, 12.0) for i in range(count)]


def loan(due: date, title: str = "Bog") -> LoanResult:
    return LoanResult("l1", title, due, False)


def ready(branch: str | None, title: str = "Reserveret") -> ReservationResult:
    return ReservationResult("r1", title, "ready", date(2026, 11, 30), pickup_branch=branch)


def walk(
    loans: Sequence[LoanResult] = (),
    reservations: Sequence[ReservationResult] = (),
    home: tuple[float, float] = HOME,
    forecast: list[ForecastHour] | None = None,
    events: Sequence[EventResult] = (),
    away: Sequence[AwayWindow] = (),
    steps: dict[date, int] | None = None,
    max_km: float = 3.0,
) -> ErrandWalk | None:
    return errand_walk(
        list(loans), list(reservations), home,
        forecast if forecast is not None else hours(local(26, 9), 7),
        list(events), list(away), steps or {}, NOW, TZ, max_km,
    )  # fmt: skip


def test_haversine_known_distance() -> None:
    # one degree of latitude is about 111.2 km
    assert haversine_km(57.0, 10.0, 58.0, 10.0) == pytest.approx(111.2, abs=0.2)
    assert haversine_km(57.0, 10.0, 57.0, 10.0) == 0


def test_walking_km_applies_the_detour_factor() -> None:
    b = BRANCHES[0]
    assert walking_km(b, HOME[0], HOME[1]) == pytest.approx(
        haversine_km(HOME[0], HOME[1], b.lat, b.lon) * 1.3
    )


def test_branch_lookup_known_alias_and_unknown() -> None:
    assert find_branch("Hovedbiblioteket") is BRANCHES[0]
    assert find_branch("  aalborg hovedbibliotek, Rendsburggade ") is BRANCHES[0]
    assert find_branch("Nørresundby") is BRANCHES[1]
    assert find_branch("Biblioteket i Atlantis") is None
    assert find_branch(None) is None
    assert find_branch("") is None


def test_loan_due_soon_gives_one_trip_to_the_nearest_branch() -> None:
    w = walk(loans=[loan(date(2026, 11, 27))])
    assert w is not None
    assert w.branch == "Hovedbiblioteket"
    assert 0 < w.distance_km < 1.5
    assert w.round_trip_km == pytest.approx(2 * w.distance_km, abs=0.02)
    assert (w.starts_at, w.ends_at) == (local(26, 9), local(26, 10))
    assert [i.title for i in w.items] == ["Bog"]
    assert w.steps == pytest.approx(w.round_trip_km * 1300, abs=10)
    assert w.step_deficit is None


def test_loan_not_due_within_four_days_gives_nothing() -> None:
    assert walk(loans=[loan(date(2026, 12, 2))]) is None
    assert walk(loans=[loan(date(2026, 11, 29))]) is not None  # exactly 4 days
    assert walk() is None


def test_ready_reservation_at_known_branch_and_unknown_branch() -> None:
    w = walk(reservations=[ready("Nørresundby Bibliotek")])
    assert w is not None and w.branch == "Nørresundby Bibliotek"
    assert walk(reservations=[ready("Ukendt filial")]) is None
    assert walk(reservations=[ready(None)]) is None


def test_not_ready_reservation_is_ignored() -> None:
    r = ReservationResult("r", "x", "waiting", None, pickup_branch="Hovedbiblioteket")
    assert walk(reservations=[r]) is None


def test_loans_join_the_pickup_branch_trip() -> None:
    w = walk(
        loans=[loan(date(2026, 11, 26), "Retur")],
        reservations=[ready("Nørresundby Bibliotek", "Hent")],
    )
    assert w is not None and w.branch == "Nørresundby Bibliotek"
    assert [i.title for i in w.items] == ["Retur", "Hent"]


def test_branch_beyond_max_distance_gives_nothing() -> None:
    assert walk(loans=[loan(date(2026, 11, 26))], home=FAR_HOME) is None
    assert walk(reservations=[ready("Svenstrup Bibliotek")], max_km=3.0) is None
    assert walk(loans=[loan(date(2026, 11, 26))], max_km=0.05) is None


def test_away_now_or_during_the_slot_gives_nothing() -> None:
    now_away = AwayWindow(NOW - timedelta(days=1), NOW + timedelta(days=3), "calendar")
    assert walk(loans=[loan(date(2026, 11, 26))], away=[now_away]) is None
    later = AwayWindow(local(26, 8), local(27, 20), "calendar")
    assert walk(loans=[loan(date(2026, 11, 26))], away=[later]) is None


def test_rain_or_no_forecast_gives_nothing_and_slot_skips_wet_hours() -> None:
    items = [loan(date(2026, 11, 26))]
    assert walk(loans=items, forecast=hours(local(26, 9), 40, rain=1.0)) is None
    assert walk(loans=items, forecast=[]) is None
    mixed = hours(local(26, 9), 2, rain=1.0) + hours(local(26, 11), 3)
    w = walk(loans=items, forecast=mixed)
    assert w is not None and w.starts_at == local(26, 11)


def test_calendar_event_blocks_the_slot() -> None:
    ev = EventResult("e", "x", local(26, 9).astimezone(TZ).isoformat(),
                     local(26, 11).astimezone(TZ).isoformat(), False)  # fmt: skip
    w = walk(loans=[loan(date(2026, 11, 26))], events=[ev])
    assert w is not None and w.starts_at == local(26, 11)


def test_slot_outside_daylight_or_horizon_is_not_used() -> None:
    night = hours(local(25, 17), 15)  # 17:00-08:00, no daylight hours
    assert walk(loans=[loan(date(2026, 11, 26))], forecast=night) is None
    beyond = hours(local(27, 11), 5)  # more than 48 h away
    assert walk(loans=[loan(date(2026, 11, 26))], forecast=beyond) is None


def test_long_walk_needs_a_longer_slot() -> None:
    home = (57.02, 9.89)
    res = [ready("Nørresundby Bibliotek")]
    w = walk(reservations=res, home=home, max_km=8.0)
    assert w is not None and w.walk_minutes > 60
    assert w.ends_at - w.starts_at == timedelta(hours=math.ceil(w.walk_minutes / 60))
    one_hour = hours(local(26, 9), 1) + hours(local(26, 12), 1)
    assert walk(reservations=res, home=home, max_km=8.0, forecast=one_hour) is None


def test_step_deficit_against_the_weekly_average() -> None:
    today = date(2026, 11, 25)
    steps = {today - timedelta(days=i): 8000 for i in range(4, 8)}
    steps |= {today - timedelta(days=i): 4000 for i in range(1, 4)}
    # average (4*8000 + 3*4000)/7 = 6285.7; 3 days expected 18857, got 12000
    assert step_deficit(steps, today) == 6857
    w = walk(loans=[loan(date(2026, 11, 26))], steps=steps)
    assert w is not None and w.step_deficit == 6857


def test_step_deficit_never_negative_and_needs_data() -> None:
    today = date(2026, 11, 25)
    busy = {today - timedelta(days=i): (15000 if i <= 3 else 5000) for i in range(1, 8)}
    assert step_deficit(busy, today) == 0
    assert step_deficit({}, today) is None
    assert step_deficit({today - timedelta(days=1): 100}, today) is None


def test_text_names_day_slot_branch_items_and_steps() -> None:
    w = walk(
        loans=[loan(date(2026, 11, 27), "Bog")],
        reservations=[ready("Hovedbiblioteket", "Reserveret")],
        steps={date(2026, 11, 24): 2000, date(2026, 11, 23): 2000, date(2026, 11, 22): 2000,
               date(2026, 11, 21): 9000, date(2026, 11, 20): 9000},
    )  # fmt: skip
    assert w is not None
    text = errand_walk_text(w, NOW, TZ)
    assert text.startswith("Errand walk tomorrow 09:00-10:00 to Hovedbiblioteket: ")
    assert "return Bog and collect Reserveret" in text
    assert "short of usual" in text and text.endswith(").")


def test_text_without_step_data_omits_the_deficit() -> None:
    w = walk(loans=[loan(date(2026, 11, 27))])
    assert w is not None
    assert "short of usual" not in errand_walk_text(w, NOW, TZ)
