from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from homeserver.core.config import Settings
from homeserver.queries import BriefResult, get_brief
from homeserver.sources.base import Record
from homeserver.store.repo import Person
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 23, 11, 0, tzinfo=UTC)  # 12:00 in Copenhagen
FRESH = NOW - timedelta(minutes=5)


class Repo:
    """Stub repository: records are (source, kind) -> list of (observed_at, payload)."""

    def __init__(
        self,
        records: dict[tuple[str, str], list[tuple[datetime, dict[str, Any]]]],
        people: list[Person] | None = None,
        broken: set[str] | None = None,
    ) -> None:
        self._records = records
        self._people = people or []
        self._broken = broken or set()

    def _all(self, source: str, kind: str) -> list[Record]:
        if source in self._broken:
            raise RuntimeError("boom")
        rows = self._records.get((source, kind), [])
        return [
            Record(source, kind, str(i), p, at)
            for i, (at, p) in enumerate(sorted(rows, key=lambda r: r[0]))
        ]

    def latest_record(self, source: str, kind: str) -> Record | None:
        rows = self._all(source, kind)
        return rows[-1] if rows else None

    def list_records(self, source: str, kind: str, since: datetime | None = None) -> list[Record]:
        return [r for r in self._all(source, kind) if since is None or r.observed_at >= since]

    def list_records_between(
        self, source: str, kind: str, start: datetime, end: datetime
    ) -> list[Record]:
        return [r for r in self._all(source, kind) if start <= r.observed_at < end]

    def get_status(self, source: str) -> None:
        return None

    def list_people(self) -> list[Person]:
        if "people" in self._broken:
            raise RuntimeError("boom")
        return self._people

    def list_gift_ideas(self, person_id: int) -> list[Any]:
        return []


def run(repo: Repo) -> BriefResult:
    settings = Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0)
    return get_brief(repo, settings, FixedClock(NOW))  # type: ignore[arg-type]


def obs(hours_ago: float, temp: float, code: int = 3, wind: float = 5.0):
    return (
        NOW - timedelta(hours=hours_ago),
        {"temperature_c": temp, "wind_kmh": wind, "weather_code": code},
    )


def weather_repo(*rows: tuple[datetime, dict[str, Any]], **kw: Any) -> Repo:
    return Repo({("weather", "current"): list(rows)}, **kw)


def test_weather_high_low_wind() -> None:
    brief = run(weather_repo(obs(5, 3.0), obs(2, 9.0), obs(0.1, 7.0, wind=12.0)))

    w = brief.weather
    assert w is not None
    assert (w.high_c, w.low_c, w.wind_kmh) == (9.0, 3.0, 12.0)
    assert w.hint is None


def test_weather_ignores_yesterday() -> None:
    brief = run(weather_repo(obs(20, -9.0), obs(0.1, 4.0)))

    assert brief.weather is not None
    assert (brief.weather.high_c, brief.weather.low_c) == (4.0, 4.0)


@pytest.mark.parametrize(
    ("code", "hint"),
    [(61, "umbrella"), (51, "umbrella"), (80, "umbrella"), (95, "umbrella"), (3, None), (71, None)],
)
def test_umbrella_hint_for_current_rain_codes(code: int, hint: str | None) -> None:
    assert run(weather_repo(obs(0.1, 5.0, code))).weather.hint == hint  # type: ignore[union-attr]


def test_umbrella_hint_for_recent_rain_but_not_old() -> None:
    assert run(weather_repo(obs(2, 5.0, 61), obs(0.1, 5.0, 3))).weather.hint == "umbrella"  # type: ignore[union-attr]
    assert run(weather_repo(obs(6, 5.0, 61), obs(0.1, 5.0, 3))).weather.hint is None  # type: ignore[union-attr]


def test_warm_hint_only_below_zero() -> None:
    assert run(weather_repo(obs(0.1, -0.1))).weather.hint == "warm"  # type: ignore[union-attr]
    assert run(weather_repo(obs(0.1, 0.0))).weather.hint is None  # type: ignore[union-attr]


def test_rain_beats_cold() -> None:
    assert run(weather_repo(obs(0.1, -2.0, 66))).weather.hint == "umbrella"  # type: ignore[union-attr]


def price_rows(prices: list[float]) -> list[tuple[datetime, dict[str, Any]]]:
    start = datetime(2026, 11, 22, 23, 0, tzinfo=UTC)  # 00:00 local
    return [(start + timedelta(hours=i), {"dkk_per_kwh": p}) for i, p in enumerate(prices)]


def test_power_cheapest_window_and_no_warning() -> None:
    prices = [1.0] * 24
    prices[2] = prices[3] = 0.1  # 02:00-04:00 local
    prices[12] = 0.5  # now is 12:00, cheap
    repo = Repo({("electricity", "spot_price"): price_rows(prices)})

    power = run(repo).power

    assert power is not None
    assert (power.cheapest_start, power.cheapest_end) == ("02:00", "04:00")
    assert power.expensive_now is False


def test_power_warning_in_top_quartile() -> None:
    prices = [1.0] * 24
    prices[12] = 5.0
    repo = Repo({("electricity", "spot_price"): price_rows(prices)})

    power = run(repo).power

    assert power is not None
    assert power.expensive_now is True


def test_no_power_without_data() -> None:
    assert run(Repo({})).power is None


EVENT = {
    "events": [
        {
            "id": "e1",
            "summary": "Standup",
            "start": "2026-11-23T14:00:00+01:00",
            "end": "2026-11-23T14:30:00+01:00",
            "all_day": False,
        }
    ]
}


def commute_rows(direction: str = "home_to_work") -> list[tuple[datetime, dict[str, Any]]]:
    return [(FRESH, {"direction": direction, "travel_seconds": 1500, "delay_seconds": 0})]


def test_commute_before_first_timed_event() -> None:
    repo = Repo(
        {
            ("commute", "drive_time"): [
                (NOW - timedelta(hours=3), {"direction": "home_to_work", "travel_seconds": 1500})
            ],
            ("gcal", "event_snapshot"): [(FRESH, EVENT)],
        }
    )
    # the sample is from today (09:00 local), so it is used as is
    commute = run(repo).commute

    assert commute is not None
    assert (commute.minutes, commute.before) == (25, "14:00")


def test_no_commute_without_timed_event_or_data() -> None:
    assert run(Repo({("commute", "drive_time"): commute_rows()})).commute is None
    assert run(Repo({("gcal", "event_snapshot"): [(FRESH, EVENT)]})).commute is None


def person(name: str, month: int, day: int) -> Person:
    return Person(1, name, month, day, None, None, NOW)


def test_birthdays_within_three_days() -> None:
    people = [
        person("Today", 11, 23),
        person("Soon", 11, 26),
        person("Later", 11, 27),
    ]

    brief = run(Repo({}, people=people))

    assert [(b.name, b.days_until) for b in brief.birthdays] == [("Today", 0), ("Soon", 3)]


@pytest.mark.parametrize(
    ("broken", "label"),
    [("electricity", "electricity"), ("commute", "commute"), ("people", "birthdays")],
)
def test_failing_source_is_reported_and_brief_survives(broken: str, label: str) -> None:
    repo = Repo(
        {("weather", "current"): [obs(0.1, 5.0)], ("gcal", "event_snapshot"): [(FRESH, EVENT)]},
        people=[],
        broken={broken},
    )

    brief = run(repo)

    assert label in brief.sections_missing
    assert brief.weather is not None
    assert [e.title for e in brief.events] == ["Standup"]


def test_failing_weather_history_keeps_current() -> None:
    repo = weather_repo(obs(0.1, 5.0), broken=set())
    repo.list_records_between = lambda *a: (_ for _ in ()).throw(RuntimeError("x"))  # type: ignore[method-assign]
    # electricity etc. also use list_records_between; only weather history must degrade
    brief = run(repo)

    assert brief.weather is not None
    assert brief.weather.temperature_c == 5.0


def _dinner_repo() -> Repo:
    tomorrow = {
        "id": "n1",
        "summary": "Dinner Jonas",
        "start": "2026-11-24T18:00:00+01:00",
        "end": "2026-11-24T20:00:00+01:00",
        "all_day": False,
    }
    past = {
        "id": "o1",
        "summary": "Dinner Jonas",
        "start": "2026-09-20T18:00:00+02:00",
        "end": "2026-09-20T20:00:00+02:00",
        "all_day": False,
    }
    return Repo(
        {
            ("gcal", "event_snapshot"): [(FRESH, {"events": [tomorrow]})],
            ("gcal", "event_history"): [(FRESH, past)],
        }
    )


def test_dossier_lines_only_in_the_evening() -> None:
    settings = Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0)
    evening = NOW.replace(hour=18)  # 19:00 in Copenhagen
    brief = get_brief(_dinner_repo(), settings, FixedClock(evening))  # type: ignore[arg-type]
    assert brief.dossier_lines == ["Dinner Jonas: last time 9 weeks ago"]
    assert run(_dinner_repo()).dossier_lines == []  # 12:00


def test_horizon_in_brief_only_with_fresh_calendar() -> None:
    koncert = {
        "id": "k",
        "summary": "Koncert",
        "start": "2026-12-01",
        "end": "2026-12-02",
        "all_day": True,
    }
    brief = run(Repo({("gcal", "event_snapshot"): [(FRESH, {"events": [koncert]})]}))
    assert brief.horizon is not None
    assert brief.horizon.next is not None
    assert brief.horizon.next.days_until == 8
    assert run(Repo({})).horizon is None


def test_brief_unusual_line_only_for_today(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import date

    from homeserver import queries
    from homeserver.normals import Unusual

    today = Unusual(date(2026, 11, 23), "cold", -8.0, 3.0, "Coldest 23 November since 2010")
    later = Unusual(date(2026, 11, 24), "cold", -8.0, 3.0, "Coldest 24 November since 2010")
    monkeypatch.setattr(queries, "get_unusual", lambda *a, **k: [later, today])
    brief = run(weather_repo(obs(0.1, 4.0)))
    assert brief.unusual == "Unusual for the season: Coldest 23 November since 2010."
    monkeypatch.setattr(queries, "get_unusual", lambda *a, **k: [later])
    assert run(weather_repo(obs(0.1, 4.0))).unusual is None
    monkeypatch.setattr(queries, "get_unusual", lambda *a, **k: [])
    assert run(weather_repo(obs(0.1, 4.0))).unusual is None


def test_brief_sun_patch_line_comes_from_the_sun_patch_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from homeserver import sun_patch_today

    monkeypatch.setattr(
        sun_patch_today,
        "get_sun_patches",
        lambda *a, **k: sun_patch_today.SunPatchResult("none", []),
    )
    assert run(weather_repo(obs(0.1, 4.0))).sun_patch is None
    monkeypatch.setattr(sun_patch_today, "sun_patch_line", lambda *a, **k: "Sun in the kitchen.")
    assert run(weather_repo(obs(0.1, 4.0))).sun_patch == "Sun in the kitchen."


def test_brief_library_event_line_comes_from_the_library_events_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from homeserver import library_events

    monkeypatch.setattr(library_events, "get_library_event_line", lambda *a, **k: None)
    assert run(weather_repo(obs(0.1, 4.0))).library_event is None
    monkeypatch.setattr(library_events, "get_library_event_line", lambda *a, **k: "Concert.")
    assert run(weather_repo(obs(0.1, 4.0))).library_event == "Concert."
