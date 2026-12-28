from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from homeserver.core.config import Settings
from homeserver.sources.base import Record
from homeserver.weekly_review import get_weekly_review, last_full_week_start
from tests.helpers import FixedClock

SETTINGS = Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0)
NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)  # Wednesday; last full week = Nov 16-22
THIS = date(2026, 11, 16)


class _NoRows(list[Any]):
    def first(self) -> None:
        return None


class FakeRepo:
    def __init__(self, records: list[Record], success: dict[str, datetime]) -> None:
        self._records = records
        self._success = success
        self.quests: list[Any] = []
        self.papercuts: list[Any] = []
        self.slow_drives: list[Any] = []
        self.climate: list[Any] = []
        self.people: list[Any] = []
        self.session = SimpleNamespace(
            get=lambda *a: None, scalars=lambda *a, **k: _NoRows()
        )  # no cached holiday years

        self.list_runs = lambda source, since: []
        self.list_almanac_dismissals = lambda: []
        self.list_purchase_verdicts = lambda: {}
        self.series_silenced_until = lambda: {}

    def list_records(self, source: str, kind: str, since: datetime | None = None) -> list[Record]:
        return sorted(
            (
                r
                for r in self._records
                if (r.source, r.kind) == (source, kind)
                and (since is None or r.observed_at >= since)
            ),
            key=lambda r: r.observed_at,
        )

    def list_records_between(
        self, source: str, kind: str, start: datetime, end: datetime
    ) -> list[Record]:
        return [r for r in self.list_records(source, kind, start) if r.observed_at < end]

    def latest_record(self, source: str, kind: str) -> Record | None:
        records = self.list_records(source, kind)
        return records[-1] if records else None

    def climate_coverage(self) -> Any:
        return object() if self.climate else None

    def list_climate_days(self, start: date, end: date) -> list[Any]:
        return [(d, t, None) for d, t in self.climate]

    def list_goals(self) -> list[Any]:
        return []

    def wish_events_since(self, since: datetime) -> list[Any]:
        return []

    def list_slow_drives(self, since: datetime) -> list[Any]:
        return [d for d in self.slow_drives if d.observed_at >= since]

    def papercuts_since(self, since: datetime) -> list[Any]:
        return [p for p in self.papercuts if p.created_at >= since]

    def list_ship_samples(self, since: date) -> list[Any]:
        return []

    def list_ship_events(self, since: datetime) -> list[Any]:
        return []

    def cooling_saved(self, start: datetime | None = None, end: datetime | None = None) -> int:
        return 0

    def list_people(self) -> list[Any]:
        return self.people

    def list_circle_people(self) -> list[Any]:
        return []

    def list_muted_rhythms(self) -> set[str]:
        return set()

    def list_fresh_start_offers(self) -> list[Any]:
        return []

    def list_quests_between(self, start: datetime, end: datetime) -> list[Any]:
        return [q for q in self.quests if start <= q.created_at < end or start <= q.starts_at < end]

    def last_went_quest(self, before: datetime) -> Any:
        went = [q for q in self.quests if q.status == "went" and q.starts_at < before]
        return max(went, key=lambda q: q.starts_at, default=None)

    def list_new_captures_before(self, before: datetime) -> list[Any]:
        return []

    def get_status(self, source: str) -> Any:
        at = self._success.get(source)
        return SimpleNamespace(last_success=at) if at else None


def _act(at: datetime, km: float = 5, minutes: int = 30) -> Record:
    payload = {"id": 1, "distance_m": km * 1000, "duration_s": minutes * 60}
    return Record("garmin", "activity", at.isoformat(), payload, at)


def _sleep(day: date, hours: float | None) -> Record:
    payload = {"sleep_seconds": None if hours is None else hours * 3600}
    return Record(
        "garmin",
        "daily_summary",
        day.isoformat(),
        payload,
        datetime(*day.timetuple()[:3], 8, tzinfo=UTC),
    )


def _done(at: datetime) -> Record:
    return Record("todoist", "task_completed", at.isoformat(), {"id": "t", "project_id": "p"}, at)


def _wx(at: datetime, temp: float, code: int) -> Record:
    return Record(
        "weather", "current", at.isoformat(), {"temperature_c": temp, "weather_code": code}, at
    )


def _review(
    records: list[Record],
    week: date | None = None,
    now: datetime = NOW,
    fetched: bool = True,
    settings: Settings = SETTINGS,
    quests: list[Any] | None = None,
    people: list[Any] | None = None,
    climate: list[Any] | None = None,
    papercuts: list[Any] | None = None,
    slow_drives: list[Any] | None = None,
):
    success = (
        dict.fromkeys(
            ("garmin", "todoist", "weather", "ynab", "gcal", "library", "github", "network"), now
        )
        if fetched
        else {}
    )
    repo = FakeRepo(records, success)
    repo.quests = quests or []
    repo.people = people or []
    repo.climate = climate or []
    repo.papercuts = papercuts or []
    repo.slow_drives = slow_drives or []
    return get_weekly_review(repo, settings, FixedClock(now), week)  # type: ignore[arg-type]


def test_default_week_is_last_full_monday_to_sunday() -> None:
    review = _review([])
    assert (review.week_start, review.week_end) == (date(2026, 11, 16), date(2026, 11, 22))
    assert last_full_week_start(date(2026, 11, 23)) == date(2026, 11, 16)  # Monday
    assert last_full_week_start(date(2026, 11, 22)) == date(2026, 11, 9)  # Sunday


def test_rejects_non_monday_and_future_weeks() -> None:
    with pytest.raises(ValueError, match="Monday"):
        _review([], week=date(2026, 11, 17))
    with pytest.raises(ValueError, match="future"):
        _review([], week=date(2026, 11, 30))


def test_activities_compare_with_previous_week() -> None:
    records = [
        _act(datetime(2026, 11, 17, 6, tzinfo=UTC), km=10, minutes=60),
        _act(datetime(2026, 11, 20, 6, tzinfo=UTC), km=5, minutes=30),
        _act(datetime(2026, 11, 10, 6, tzinfo=UTC), km=6, minutes=45),
    ]
    section = _review(records).sections["activities"]
    assert (section["count"].this_week, section["count"].previous_week, section["count"].delta) == (
        2,
        1,
        1,
    )
    assert section["distance_km"].this_week == 15.0
    assert section["distance_km"].delta == 9.0
    assert section["duration_h"].this_week == 1.5
    assert section["duration_h"].previous_week == 0.8


def test_sleep_average_and_nights_skip_gaps() -> None:
    records = [_sleep(THIS + timedelta(days=n), h) for n, h in [(0, 8), (1, 6), (2, None)]]
    records.append(_sleep(THIS - timedelta(days=7), 7))
    section = _review(records).sections["sleep"]
    assert section["average_hours"].this_week == 7.0
    assert section["average_hours"].previous_week == 7.0
    assert section["average_hours"].delta == 0.0
    assert section["nights_recorded"].this_week == 2
    assert section["nights_recorded"].previous_week == 1


def test_tasks_completed_counted_per_week() -> None:
    records = [
        _done(datetime(2026, 11, 17, 9, tzinfo=UTC)),
        _done(datetime(2026, 11, 18, 9, tzinfo=UTC)),
        _done(datetime(2026, 11, 22, 9, tzinfo=UTC)),
        _done(datetime(2026, 11, 23, 9, tzinfo=UTC)),  # after the week
        _done(datetime(2026, 11, 12, 9, tzinfo=UTC)),
    ]
    metric = _review(records).sections["tasks"]["completed"]
    assert (metric.this_week, metric.previous_week, metric.delta) == (3, 1, 2)


def test_weather_range_rainy_and_snowy_days() -> None:
    records = [
        _wx(datetime(2026, 11, 16, 10, tzinfo=UTC), 2.0, 3),
        _wx(datetime(2026, 11, 17, 10, tzinfo=UTC), -1.5, 71),
        _wx(datetime(2026, 11, 17, 14, tzinfo=UTC), 4.0, 73),
        _wx(datetime(2026, 11, 18, 10, tzinfo=UTC), 8.0, 63),
        _wx(datetime(2026, 11, 18, 14, tzinfo=UTC), 7.0, 61),
        _wx(datetime(2026, 11, 10, 10, tzinfo=UTC), 5.0, 63),
    ]
    section = _review(records).sections["weather"]
    assert section["temperature_min_c"].this_week == -1.5
    assert section["temperature_max_c"].this_week == 8.0
    assert section["rainy_days"].this_week == 1
    assert section["snowy_days"].this_week == 1
    assert section["rainy_days"].delta == 0
    assert section["temperature_min_c"].previous_week == 5.0


def test_missing_previous_week_leaves_delta_none() -> None:
    section = _review([_wx(datetime(2026, 11, 16, 10, tzinfo=UTC), 2.0, 3)]).sections["weather"]
    assert section["temperature_max_c"].previous_week is None
    assert section["temperature_max_c"].delta is None


def test_week_without_garmin_data_lists_garmin_and_drops_sections() -> None:
    review = _review([_done(datetime(2026, 11, 17, 9, tzinfo=UTC))])
    assert "garmin" in review.sources_missing
    assert "activities" not in review.sections and "sleep" not in review.sections
    assert "todoist" not in review.sources_missing


def test_stale_source_is_listed_even_with_data() -> None:
    old = datetime(2026, 11, 18, tzinfo=UTC)  # last fetch before the week ended
    repo = FakeRepo([_act(datetime(2026, 11, 17, 6, tzinfo=UTC))], {"garmin": old})
    review = get_weekly_review(repo, SETTINGS, FixedClock(NOW))  # type: ignore[arg-type]
    assert "garmin" in review.sources_missing
    assert "activities" in review.sections


def test_week_boundaries_follow_local_midnight_across_dst_end() -> None:
    # Summer time ends Sunday 2026-10-25: that week has 169 hours.
    now = datetime(2026, 11, 3, 12, tzinfo=UTC)
    records = [
        _act(datetime(2026, 10, 18, 22, 30, tzinfo=UTC)),  # Mon 00:30 CEST: in the week
        _act(datetime(2026, 10, 18, 21, 30, tzinfo=UTC)),  # Sun 23:30 CEST: previous week
        _act(datetime(2026, 10, 25, 22, 30, tzinfo=UTC)),  # Sun 23:30 CET: in the week
        _act(datetime(2026, 10, 25, 23, 30, tzinfo=UTC)),  # Mon 00:30 CET: next week
    ]
    section = _review(records, week=date(2026, 10, 19), now=now).sections["activities"]
    assert section["count"].this_week == 2
    assert section["count"].previous_week == 1


def _cat(month: str, name: str, budgeted: float, activity: float, group: str = "Bills") -> Record:
    payload = {
        "name": name,
        "group": group,
        "budgeted": budgeted,
        "activity": activity,
        "balance": budgeted + activity,
        "month": f"{month}-01",
    }
    return Record("ynab", "category", f"{month}-01:{name}", payload, NOW)


def test_spending_aggregates_month_and_skips_ignored_groups() -> None:
    records = [
        _cat("2026-11", "Rent", 1000, -800),
        _cat("2026-11", "Food", 500, -100),
        _cat("2026-11", "Card", 999, -999, group="Credit Card Payments"),
        _cat("2026-10", "Rent", 1000, -1000),
    ]
    section = _review(records).sections["spending"]
    assert section["month_budgeted"].this_week == 1500
    assert section["month_spent"].this_week == 900
    assert section["month_spent_share"].this_week == 0.6
    assert section["month_spent"].previous_week == 900  # same month: Nov 9-15 ends in November


def test_spending_previous_month_compared_across_month_boundary() -> None:
    now = datetime(2026, 12, 9, 12, tzinfo=UTC)
    records = [_cat("2026-12", "Rent", 100, -50), _cat("2026-11", "Rent", 100, -80)]
    section = _review(records, now=now).sections["spending"]  # week Nov 30 - Dec 6
    assert section["month_spent"].this_week == 50
    assert section["month_spent"].previous_week == 80
    assert section["month_spent"].delta == -30


def _snap(at: datetime, events: list[dict[str, Any]]) -> Record:
    return Record("gcal", "event_snapshot", at.isoformat(), {"events": events}, at)


def _ev(id: str, start: str, end: str, all_day: bool = False) -> dict[str, Any]:
    return {"id": id, "summary": "secret", "start": start, "end": end, "all_day": all_day}


def test_calendar_counts_events_and_timed_hours_deduplicated() -> None:
    e1 = _ev("a", "2026-11-17T09:00:00+01:00", "2026-11-17T11:30:00+01:00")
    e2 = _ev("b", "2026-11-18", "2026-11-19", all_day=True)
    old = _ev("c", "2026-11-10T09:00:00+01:00", "2026-11-10T10:00:00+01:00")
    outside = _ev("d", "2026-11-23T09:00:00+01:00", "2026-11-23T10:00:00+01:00")
    records = [
        _snap(datetime(2026, 11, 16, 6, tzinfo=UTC), [e1, old]),
        _snap(datetime(2026, 11, 19, 6, tzinfo=UTC), [e1, e2, outside]),
    ]
    section = _review(records).sections["calendar"]
    assert section["events"].this_week == 2
    assert section["hours"].this_week == 2.5
    assert section["events"].previous_week == 1
    assert section["hours"].previous_week == 1.0


def _loan(id: str, loan_date: str | None) -> dict[str, Any]:
    return {"id": id, "title": "Secret book", "due": "2026-12-01", "loan_date": loan_date}


def _lib(at: datetime, loans: list[dict[str, Any]]) -> Record:
    return Record("library", "library_snapshot", at.isoformat(), {"loans": loans}, at)


def test_library_loans_started_and_returned() -> None:
    records = [
        _lib(datetime(2026, 11, 15, 6, tzinfo=UTC), [_loan("old", "2026-11-01"), _loan("x", None)]),
        _lib(
            datetime(2026, 11, 18, 6, tzinfo=UTC),
            [_loan("old", "2026-11-01"), _loan("new", "2026-11-17")],
        ),
        _lib(datetime(2026, 11, 21, 6, tzinfo=UTC), [_loan("new", "2026-11-17")]),
    ]
    section = _review(records).sections["library"]
    assert section["loans_started"].this_week == 1
    assert section["loans_returned"].this_week == 2  # "old" and "x" are gone


def _dev(at: datetime, merged: int) -> Record:
    payload = {"backlog": 3, "ideas": 1, "merged_24h": merged}
    return Record("github", "dev_activity", at.isoformat(), payload, at)


def test_dev_activity_sums_last_fetch_of_each_day() -> None:
    records = [
        _dev(datetime(2026, 11, 17, 6, tzinfo=UTC), 1),
        _dev(datetime(2026, 11, 17, 18, tzinfo=UTC), 3),
        _dev(datetime(2026, 11, 18, 18, tzinfo=UTC), 2),
        _dev(datetime(2026, 11, 11, 18, tzinfo=UTC), 4),
    ]
    metric = _review(records).sections["dev_activity"]["prs_merged"]
    assert (metric.this_week, metric.previous_week, metric.delta) == (5, 4, 1)


def _checkin(day: date, mood: int, energy: int) -> Record:
    payload = {"mood": mood, "energy": energy, "note": "private text"}
    return Record("checkin", "checkin", day.isoformat(), payload, NOW)


def test_mood_section_absent_without_checkins_and_not_reported_missing() -> None:
    review = _review([])
    assert "mood" not in review.sections
    assert "checkin" not in review.sources_missing


def test_mood_averages_when_checkins_exist() -> None:
    records = [_checkin(THIS, 4, 2), _checkin(THIS + timedelta(days=1), 2, 4)]
    section = _review(records).sections["mood"]
    assert section["average_mood"].this_week == 3.0
    assert section["average_energy"].this_week == 3.0
    assert section["checkins"].this_week == 2
    assert section["average_mood"].previous_week is None


def test_absent_new_sections_are_named_in_sources_missing() -> None:
    review = _review([])
    for name in ("ynab", "gcal", "library", "github"):
        assert name in review.sources_missing
    for name in ("spending", "calendar", "library", "dev_activity"):
        assert name not in review.sections


def test_result_holds_only_numeric_aggregates() -> None:
    records = [
        _cat("2026-11", "Payee Name", 100, -10),
        _snap(
            datetime(2026, 11, 16, 6, tzinfo=UTC),
            [_ev("a", "2026-11-17T09:00:00+01:00", "2026-11-17T10:00:00+01:00")],
        ),
        _lib(datetime(2026, 11, 18, 6, tzinfo=UTC), [_loan("n", "2026-11-17")]),
        _dev(datetime(2026, 11, 17, 6, tzinfo=UTC), 1),
        _checkin(THIS, 4, 2),
    ]
    review = _review(records)
    assert {"spending", "calendar", "library", "dev_activity", "mood"} <= set(review.sections)
    for section in review.sections.values():
        for metric in section.values():
            for value in (metric.this_week, metric.previous_week, metric.delta):
                assert value is None or isinstance(value, float | int)
    text = repr(review)
    for private in ("Payee Name", "secret", "Secret book", "private text"):
        assert private not in text


PHONE = "02:00:00:00:00:02"
OWNER = Settings(
    database_url="postgresql://x", home_lat=1.0, home_lon=2.0, presence_device_macs=PHONE
)


def _presence(at: datetime, online: bool) -> Record:
    payload = {"mac": PHONE, "online": online}
    return Record("network", "presence_change", f"{PHONE}@{at.isoformat()}", payload, at)


def test_presence_rows_days_out_and_longest_indoor_streak() -> None:
    def local(day: int, hour: int) -> datetime:
        return datetime(2026, 11, day, hour - 1, tzinfo=UTC)  # Copenhagen is UTC+1 in November

    records = [
        _presence(local(9, 8), True),
        _presence(local(10, 12), False),  # previous week: out on Tuesday the 10th
        _presence(local(10, 14), True),
        _presence(local(17, 12), False),  # this week: out on Tuesday the 17th and Friday the 20th
        _presence(local(17, 14), True),
        _presence(local(20, 12), False),
        _presence(local(20, 13), True),
    ]
    section = _review(records, settings=OWNER).sections["presence"]
    assert section["days_out"].this_week == 2
    assert section["days_out"].previous_week == 1
    assert section["days_out"].delta == 1
    # Mon 16 + Tue 17(out) ... Wed 18, Thu 19 indoors = 2; Sat 21, Sun 22 = 2.
    assert section["longest_indoor_streak_days"].this_week == 2


def test_presence_section_absent_without_device_and_then_not_missing() -> None:
    review = _review([_presence(datetime(2026, 11, 17, 8, tzinfo=UTC), True)])
    assert "presence" not in review.sections
    assert "network" not in review.sources_missing


def test_presence_without_history_is_reported_missing() -> None:
    review = _review([], settings=OWNER)
    assert "presence" not in review.sections
    assert "network" in review.sources_missing


def _daily(day: int, rise: tuple[int, int], sset: tuple[int, int]) -> Record:
    """A weather record fetched on the 15th that carries the sun times of November `day` (UTC)."""
    at = datetime(2026, 11, 15, 6, tzinfo=UTC)
    daily = {
        "date": f"2026-11-{day}",
        "sunrise": datetime(2026, 11, day, *rise, tzinfo=UTC).isoformat(),
        "sunset": datetime(2026, 11, day, *sset, tzinfo=UTC).isoformat(),
        "daylight_seconds": 1,
    }
    return Record("weather", "current", f"{at.isoformat()}-{day}", {"daily": [daily]}, at)


def _light_records() -> list[Record]:
    def at(day: int, h: int, m: int = 0) -> datetime:
        return datetime(2026, 11, day, h, m, tzinfo=UTC)

    return [
        _daily(10, (7, 0), (15, 0)),
        _daily(17, (7, 0), (15, 0)),
        _daily(18, (7, 0), (15, 0)),
        _presence(at(9, 7), True),
        _presence(at(10, 10), False),  # previous week: out 10:00-11:00 = 60 min in daylight
        _presence(at(10, 11), True),
        _presence(at(17, 12), False),  # this week: out 12:00-13:00 = 60 min
        _presence(at(17, 13), True),
        _presence(at(18, 14), False),  # out 14:00-17:00, only 14:00-15:00 is daylight
        _presence(at(18, 17), True),
        _presence(at(19, 20), False),  # 20:00-22:00 at night: no daylight that day, not counted
        _presence(at(19, 22), True),
    ]


def test_light_row_counts_only_away_minutes_in_daylight_and_shows_the_trend() -> None:
    row = _review(_light_records(), settings=OWNER).sections["light"][
        "estimated_outdoor_daylight_minutes"
    ]
    assert row.this_week == 120
    assert row.previous_week == 60
    assert row.delta == 60


def test_light_row_absent_without_presence_or_daylight() -> None:
    assert "light" not in _review(_light_records()).sections  # no presence device configured
    only_presence = [r for r in _light_records() if r.source == "network"]
    assert "light" not in _review(only_presence, settings=OWNER).sections


def test_light_row_ignores_a_day_long_trip() -> None:
    records = [r for r in _light_records() if r.source == "weather"] + [
        _presence(datetime(2026, 11, 16, 6, tzinfo=UTC), True),
        _presence(datetime(2026, 11, 17, 8, tzinfo=UTC), False),  # away 2 days: a trip
        _presence(datetime(2026, 11, 19, 8, tzinfo=UTC), True),
    ]
    row = _review(records, settings=OWNER).sections["light"]["estimated_outdoor_daylight_minutes"]
    assert row.this_week == 0


def _graveyard_snaps() -> list[Record]:
    def snap(day: int, due: str) -> Record:
        at = datetime(2026, 11, day, 6, tzinfo=UTC)
        tasks = [
            {"id": "a", "content": "Fix bike", "due": due, "project_id": "p", "labels": ["home"]},
            {"id": "b", "content": "Calm", "due": "2026-12-01", "project_id": "p", "labels": []},
        ]
        return Record("todoist", "task_snapshot", at.isoformat(), {"tasks": tasks}, at)

    return [
        snap(18, "2026-11-18"),
        snap(19, "2026-11-19"),
        snap(20, "2026-11-20"),
        snap(21, "2026-11-21"),
    ]


def test_graveyard_lists_stuck_tasks_and_the_worst_label() -> None:
    review = _review(_graveyard_snaps())

    assert review.graveyard is not None
    assert [(t.id, t.content, t.postponements) for t in review.graveyard.tasks] == [
        ("a", "Fix bike", 3)
    ]
    assert review.graveyard.top_label is not None
    assert review.graveyard.top_label.key == "home"
    assert review.graveyard.top_project is not None
    assert review.graveyard.top_project.key == "p"


def test_graveyard_is_none_when_nothing_is_stuck() -> None:
    assert _review(_graveyard_snaps()[:2]).graveyard is None
    assert _review([]).graveyard is None


def _forecast_records(days: int) -> list[Record]:
    out: list[Record] = []
    for i in range(days):
        day = date(2026, 10, 1) + timedelta(days=i)
        at = datetime(day.year, day.month, day.day, 6, tzinfo=UTC)
        hours = [
            {"time": f"{day.isoformat()}T{h:02d}:00", "temp_c": 10.0, "precip_mm": 0, "wind_kmh": 5}
            for h in range(24)
        ]
        out.append(
            Record("weather_forecast", "observed_hours", day.isoformat(), {"hours": hours}, at)
        )
        for model, off in (("dmi_seamless", 1.0), ("ecmwf_ifs025", 2.0)):
            fc = [{**h, "temp_c": 10.0 + off} for h in hours]
            payload = {"day": day.isoformat(), "model": model, "hours": fc}
            out.append(
                Record("weather_forecast", "forecast_snapshot", f"{model}-{day}", payload, at)
            )
    return out


def test_forecast_line_names_the_best_model_once_there_is_enough_data() -> None:
    line = _review(_forecast_records(25)).forecast_line
    assert line is not None
    assert "25 verified days" in line
    assert "temperature: DMI best on 25 of 25 days" in line


def test_forecast_line_absent_before_enough_data() -> None:
    assert _review(_forecast_records(5)).forecast_line is None
    assert _review([]).forecast_line is None


def _quest(status: str, day: int, title: str = "Kunsten late opening") -> Any:
    at = datetime(2026, 11, day, 18, 30, tzinfo=UTC)
    created = at - timedelta(days=3) if day < 20 else at
    return SimpleNamespace(status=status, title=title, starts_at=at, created_at=created)


def test_quest_line_counts_done_this_month_with_last_stamp() -> None:
    quests = [
        _quest("went", 5, "Old one"),
        _quest("went", 12),
        _quest("expired", 15),
        _quest("went", 19, "Dune"),
    ]
    assert (
        _review([], quests=quests).quest_line
        == "Quests done this month: 3 (last stamp: Dune, 19 Nov)"
    )


def test_quest_line_zero_done_but_proposed_is_shown() -> None:
    line = _review([], quests=[_quest("expired", 15)]).quest_line
    assert line == "Quests done this month: 0"


def test_quest_line_omitted_without_quests() -> None:
    assert _review([]).quest_line is None


def test_quest_line_ignores_quests_after_the_week() -> None:
    assert _review([], quests=[_quest("went", 24)]).quest_line is None


def _cut(day: int, month: int = 11, card: str = "weather") -> Any:
    return SimpleNamespace(
        id=day * 100 + month,
        created_at=datetime(2026, month, day, 10, tzinfo=UTC),
        screen="day",
        card=card,
        text=None,
    )


def test_papercut_line_counts_the_week_and_recurring_clusters() -> None:
    cuts = [_cut(10), _cut(17), _cut(18), _cut(19, card="clock")]  # 16-22 Nov is the review week
    assert _review([], papercuts=cuts).papercut_line == "3 papercuts, 1 recurring"


def test_papercut_line_omitted_without_papercuts_that_week() -> None:
    assert _review([]).papercut_line is None
    assert _review([], papercuts=[_cut(10)]).papercut_line is None


def _nice(id: str, start: str) -> dict[str, Any]:
    return {**_ev(id, start, start, all_day=True), "summary": "Koncert"}


def test_horizon_line_longest_stretch_with_nice_item_on_day_three() -> None:
    records = [_snap(datetime(2026, 11, 19, 6, tzinfo=UTC), [_nice("a", "2026-11-18")])]
    review = _review(records)
    assert review.horizon_line == "Longest stretch with nothing to look forward to: 4 days"


def test_horizon_line_whole_week_empty() -> None:
    records = [_snap(datetime(2026, 11, 19, 6, tzinfo=UTC), [_ev("a", "2026-11-18", "2026-11-19")])]
    assert (
        _review(records).horizon_line == "Longest stretch with nothing to look forward to: 7 days"
    )


def test_horizon_line_omitted_without_calendar_data() -> None:
    assert _review([]).horizon_line is None


def _runs_repo(repo: FakeRepo, missing: dict[str, set[date]]) -> None:
    """Hourly-ish run log from Nov 1; days in `missing[source]` have no successful run."""

    def list_runs(source: str, since: datetime) -> list[Any]:
        out = []
        t = datetime(2026, 11, 1, tzinfo=UTC)
        while t < NOW:
            if t.date() not in missing.get(source, set()):
                out.append(SimpleNamespace(started_at=t, ok=True))
            t += timedelta(minutes=30)
        return out

    repo.list_runs = list_runs  # type: ignore[attr-defined]


def test_missing_garmin_day_is_left_out_with_a_note() -> None:
    records = [
        _act(datetime(2026, 11, 17, 10, tzinfo=UTC), km=5),
        _act(datetime(2026, 11, 18, 10, tzinfo=UTC), km=7),
    ]
    settings = Settings(
        database_url="postgresql://x", home_lat=1.0, home_lon=2.0, garmin_interval_minutes=30
    )

    def run(missing: dict[str, set[date]]):
        repo = FakeRepo(records, dict.fromkeys(("garmin", "todoist", "weather"), NOW))
        _runs_repo(repo, missing)
        return get_weekly_review(repo, settings, FixedClock(NOW), THIS)  # type: ignore[arg-type]

    full = run({})
    gap = run({"garmin": {date(2026, 11, 18)}})
    assert full.sections["activities"]["distance_km"].this_week == 12.0
    assert gap.sections["activities"]["distance_km"].this_week == 5.0
    assert "1 day of garmin data is incomplete and left out" in gap.notes
    assert not any("garmin" in n for n in full.notes)


def _triage(at: datetime, task: str, action: str) -> Record:
    payload = {"task_id": task, "action": action, "from": None, "to": None}
    return Record("todoist", "triage_action", f"{task}@{at.isoformat()}@{action}", payload, at)


def test_triage_line_counts_tasks_and_buried_in_the_week() -> None:
    mon = datetime(2026, 11, 17, 16, 0, tzinfo=UTC)
    records = [
        _triage(mon, "a", "reschedule"),
        _triage(mon + timedelta(minutes=1), "b", "bury"),
        _triage(mon + timedelta(minutes=2), "c", "complete"),
        _triage(mon + timedelta(minutes=3), "d", "bury"),
        _triage(mon + timedelta(minutes=4), "a", "reschedule"),  # same task again (e.g. undo)
        _triage(datetime(2026, 11, 10, 16, 0, tzinfo=UTC), "x", "bury"),  # week before
        _triage(datetime(2026, 11, 24, 16, 0, tzinfo=UTC), "y", "bury"),  # after the week
    ]
    assert _review(records).triage_line == "triaged 4 tasks, 2 buried"


def test_triage_line_singular_and_omitted_without_actions() -> None:
    at = datetime(2026, 11, 18, 16, 0, tzinfo=UTC)
    assert _review([_triage(at, "a", "complete")]).triage_line == "triaged 1 task, 0 buried"
    assert _review([]).triage_line is None


def test_third_time_line_counts_the_stop_card_answers_in_the_week() -> None:
    mon = datetime(2026, 11, 17, 16, 0, tzinfo=UTC)
    records = [
        _triage(mon, "a", "shrink"),
        _triage(mon + timedelta(minutes=1), "b", "shrink"),
        _triage(mon + timedelta(minutes=2), "c", "drop"),
        _triage(mon + timedelta(minutes=3), "d", "wait"),
        _triage(mon + timedelta(minutes=4), "e", "move_anyway"),
        _triage(mon + timedelta(minutes=5), "f", "bury"),  # an ordinary triage action
        _triage(datetime(2026, 11, 10, 16, 0, tzinfo=UTC), "x", "shrink"),  # week before
        _triage(datetime(2026, 11, 24, 16, 0, tzinfo=UTC), "y", "drop"),  # after the week
    ]
    assert _review(records).third_time_line == (
        "Tredje gang: 5 kort, 2 gjort mindre, 1 sluppet, 1 flyttet alligevel"
    )


def test_third_time_line_is_omitted_without_stop_card_answers() -> None:
    at = datetime(2026, 11, 18, 16, 0, tzinfo=UTC)
    assert _review([_triage(at, "a", "bury")]).third_time_line is None
    assert _review([]).third_time_line is None


def test_bridge_line_names_the_free_bridge_days_ahead() -> None:
    review = _review([])  # NOW is Monday 23 Nov 2026; no calendar, so every day is free
    assert review.bridge_line == "Bridge days ahead: Fri 7 May (4 days off)"


def test_bridge_line_is_omitted_when_the_calendar_has_that_day() -> None:
    ev = _ev("b", "2027-05-07", "2027-05-08", all_day=True)
    snap = _snap(datetime(2026, 11, 23, 6, tzinfo=UTC), [ev])
    assert _review([snap]).bridge_line is None


def _climate_for(day: date) -> list[Any]:
    rows = []
    for year in range(1991, 2021):
        for offset in range(-10, 11):
            d = date(year, day.month, day.day) + timedelta(days=offset)
            rows.append((d, 2.0 + ((year * 7 + offset * 3) % 7) - 3))
    return rows


def _day_obs(day: date, temp: float) -> list[Record]:
    return [_wx(datetime(*day.timetuple()[:3], h, tzinfo=UTC), temp, 3) for h in range(6, 18)]


def test_unusual_line_names_the_most_unusual_day_of_the_week() -> None:
    mon = date(2026, 11, 16)
    records = _day_obs(mon, 2.0) + _day_obs(date(2026, 11, 18), 20.0)
    review = _review(records, climate=_climate_for(mon))
    assert review.unusual_line is not None
    assert review.unusual_line.startswith("Most unusual day: Wed 18 November, 20.0 C")


def test_unusual_line_absent_on_ordinary_weeks_or_without_climate() -> None:
    mon = date(2026, 11, 16)
    records = _day_obs(mon, 2.0)
    assert _review(records, climate=_climate_for(mon)).unusual_line is None
    assert _review(_day_obs(mon, 20.0)).unusual_line is None


RULES = """
areas:
  work:
    keywords: [standup]
  health:
    keywords: [therapy]
    private: true
"""


def _event(day: date, summary: str, hours: int = 2) -> Record:
    start = datetime(*day.timetuple()[:3], 9, tzinfo=UTC)
    end = start + timedelta(hours=hours)
    payload = {
        "id": summary,
        "summary": summary,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "all_day": False,
    }
    return Record("gcal", "event_history", f"{summary}@{day}", payload, start)


def _mirror_review(tmp_path: Any, week: date, now: datetime, rules: str | None = RULES):
    path = tmp_path / "rules.yaml"
    path.write_text(rules or "")
    settings = SETTINGS.model_copy(
        update={"priorities_file": str(path) if rules is not None else None, "timezone": "UTC"}
    )
    records = [_event(date(2026, 11, 3), "Standup"), _event(date(2026, 11, 4), "Therapy")]
    return _review(records, week=week, now=now, settings=settings)


FIRST_SUNDAY_WEEK = date(2026, 11, 30)  # its Sunday, 6 December, is the first of the month
FIRST_SUNDAY_NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def test_priorities_mirror_on_the_first_sunday_of_the_month(tmp_path: Any) -> None:
    review = _mirror_review(tmp_path, FIRST_SUNDAY_WEEK, FIRST_SUNDAY_NOW)
    line = review.priorities_line
    assert line is not None
    assert line.startswith("Stated versus lived: In 2026-11")
    assert "work 2 h" in line


def test_priorities_mirror_never_shows_private_areas(tmp_path: Any) -> None:
    line = _mirror_review(tmp_path, FIRST_SUNDAY_WEEK, FIRST_SUNDAY_NOW).priorities_line
    assert line is not None
    assert "health" not in line.lower()
    assert "therapy" not in line.lower()


def test_priorities_mirror_absent_on_other_weeks(tmp_path: Any) -> None:
    other = date(2026, 12, 7)  # Sunday 13 December
    now = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
    assert _mirror_review(tmp_path, other, now).priorities_line is None


def test_priorities_mirror_absent_when_the_feature_is_off(tmp_path: Any) -> None:
    review = _mirror_review(tmp_path, FIRST_SUNDAY_WEEK, FIRST_SUNDAY_NOW, rules=None)
    assert review.priorities_line is None


def test_priorities_mirror_absent_for_an_empty_month(tmp_path: Any) -> None:
    week = date(2026, 3, 30)  # Sunday 5 April; February-March data does not exist
    now = datetime(2026, 4, 8, 12, 0, tzinfo=UTC)
    assert _mirror_review(tmp_path, week, now).priorities_line is None


def _lunches(who: str, last_days_ago: int, gap: int = 21, n: int = 4) -> list[Record]:
    out = []
    for i in range(n):
        at = NOW - timedelta(days=last_days_ago + gap * i)
        ev = {"id": f"{who}{i}", "summary": f"Frokost med {who}", "start": at.isoformat()}
        out.append(Record("gcal", "event_history", f"{who}{i}", ev, at))
    return out


def _calendar_snapshot() -> Record:
    return Record("gcal", "event_snapshot", "s", {"events": []}, NOW)


def test_circle_rows_list_overdue_birthday_people_with_slots() -> None:
    people = [SimpleNamespace(id=1, name="Mette Hansen")]
    review = _review([*_lunches("Mette", 63), _calendar_snapshot()], people=people)
    [row] = review.circle
    assert (row.name, row.weeks_since, row.typical_gap_weeks) == ("Mette", 9, 3)
    assert row.free_slots == ["Wednesday evening", "Thursday evening"]
    assert row.line == (
        "Mette: 9 weeks, you usually meet every 3. "
        "You are free Wednesday evening and Thursday evening"
    )


def test_circle_row_without_calendar_snapshot_has_no_slot_part() -> None:
    people = [SimpleNamespace(id=1, name="Mette")]
    [row] = _review(_lunches("Mette", 63), people=people).circle
    assert row.free_slots == []
    assert row.line == "Mette: 9 weeks, you usually meet every 3"


def test_circle_is_empty_without_people_or_when_nobody_is_overdue() -> None:
    assert _review(_lunches("Mette", 63)).circle == []
    people = [SimpleNamespace(id=1, name="Mette")]
    assert _review(_lunches("Mette", 5), people=people).circle == []


def test_circle_keeps_only_the_three_most_overdue() -> None:
    names = ["Anna", "Bent", "Carl", "Dina"]
    people = [SimpleNamespace(id=i, name=n) for i, n in enumerate(names)]
    records = [r for i, n in enumerate(names) for r in _lunches(n, 60 + i * 20)]
    assert [r.name for r in _review(records, people=people).circle] == ["Dina", "Carl", "Bent"]


def _agent_run(agent: str, start: datetime) -> Record:
    payload = {
        "agent": agent,
        "start": start.isoformat(),
        "end": (start + timedelta(minutes=30)).isoformat(),
        "exit_code": 0,
    }
    return Record("agent_runs", "agent_run", f"{agent}|{start.isoformat()}", payload, start)


def test_yield_line_covers_the_review_week() -> None:
    start = datetime(2026, 11, 18, 4, 0, tzinfo=UTC)
    usage = Record(
        "claude_usage",
        "usage_hour",
        "h",
        {"input_tokens": 2_000_000, "output_tokens": 0},
        start,
    )
    line = _review([_agent_run("autopilot", start), usage]).yield_line
    assert line is not None and line.startswith("autopilot 1.0M tokens, 0 PRs")


def test_yield_line_omitted_without_runs_in_the_week() -> None:
    other_week = datetime(2026, 11, 10, 4, 0, tzinfo=UTC)
    assert _review([]).yield_line is None
    assert _review([_agent_run("autopilot", other_week)]).yield_line is None


def _slow(days_ago: int, venue: str | None, lost: float, kind: str = "event") -> Any:
    return SimpleNamespace(
        observed_at=NOW - timedelta(days=days_ago),
        direction="home_to_work",
        minutes_lost=lost,
        cause_kind=kind if venue else "none",
        cause_label=venue or "no known cause",
        venue=venue,
    )


def test_slow_drive_line_lists_top_three_repeat_offenders_with_average_minutes() -> None:
    drives = [_slow(d, "Gigantium", 10) for d in (1, 8, 15)]
    drives += [_slow(d, "Messecenter", 6) for d in (2, 9, 16, 23)]
    drives += [_slow(d, "Arena", 4) for d in (3, 10, 17)]
    drives += [_slow(d, "Hall", 3) for d in (4, 11, 18)]
    drives += [_slow(5, "Once", 20)]
    line = _review([], slow_drives=drives).slow_drive_line
    assert (
        line == "Repeat slow drives: Messecenter 4x, avg 6 min; "
        "Gigantium 3x, avg 10 min; Arena 3x, avg 4 min"
    )


def test_slow_drive_line_omitted_without_repeat_causes() -> None:
    assert _review([]).slow_drive_line is None
    drives = [_slow(1, "Gigantium", 10), _slow(8, "Gigantium", 10)]
    assert _review([], slow_drives=drives).slow_drive_line is None
    unknown = [_slow(d, None, 5) for d in (1, 8, 15)]
    assert _review([], slow_drives=unknown).slow_drive_line is None


def _shipped_week(week: str, sentences: list[str]) -> Record:
    items = [{"area": "A", "sentence": s, "link": None} for s in sentences]
    at = datetime(2026, 11, 22, 7, 0, tzinfo=UTC)
    return Record("shipped", "shipped_week", week, {"week": week, "items": items}, at)


def test_shipped_section_lists_the_review_weeks_sentences() -> None:
    records = [
        _shipped_week("2026-W47", ["Edition: card"]),  # review week 16-22 Nov
        _shipped_week("2026-W46", ["Old: thing"]),
    ]
    assert _review(records).shipped == ["Edition: card"]


def test_shipped_section_omitted_when_empty_or_missing() -> None:
    assert _review([]).shipped == []
    assert _review([_shipped_week("2026-W47", [])]).shipped == []


def _line_probe(target: str, at: datetime, latency: float | None) -> Record:
    payload = {"target": target, "ok": latency is not None, "latency_ms": latency}
    return Record("line", "probe", f"{target}@{at.isoformat()}", payload, at)


def test_line_line_names_an_outage_in_the_review_week() -> None:
    start = datetime(2026, 11, 18, 10, 0, tzinfo=UTC)
    records = []
    for i in range(20):
        down = 5 <= i < 10
        at = start + timedelta(minutes=i)
        records.append(_line_probe("router", at, 1.0))
        records.append(_line_probe("https", at, None if down else 30.0))
    line = _review(records).line_line
    assert line is not None and line.startswith("Line: 1 ISP outage")


def test_line_line_is_omitted_when_the_line_was_fine_or_the_outage_is_outside_the_week() -> None:
    start = datetime(2026, 11, 18, 10, 0, tzinfo=UTC)
    fine = [_line_probe("https", start + timedelta(minutes=i), 30.0) for i in range(20)]
    assert _review(fine).line_line is None
    other = datetime(2026, 11, 10, 10, 0, tzinfo=UTC)
    down = [_line_probe("https", other + timedelta(minutes=i), None) for i in range(10)]
    assert _review(down).line_line is None


def test_dead_series_rows_come_from_the_pending_candidates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cand = {
        "series_id": "gym",
        "name": "Gym",
        "evidence": "Gym: 3 of the last 5 cancelled",
        "bad": 3,
    }
    monkeypatch.setattr(
        "homeserver.weekly_review.dead_series_review_rows",
        lambda *_: [{k: cand[k] for k in ("series_id", "name", "evidence")}],
    )
    assert _review([]).dead_series == [
        {"series_id": "gym", "name": "Gym", "evidence": "Gym: 3 of the last 5 cancelled"}
    ]


def test_dead_series_is_empty_without_candidates() -> None:
    assert _review([]).dead_series == []


def _dark_snap(name: str, day: str, registered: bool, parked: bool = False) -> Record:
    payload = {"name": name, "registered": registered, "parked": parked, "missing": []}
    at = datetime.fromisoformat(f"{day}T07:00:00+00:00")
    return Record("dark_launches", "snapshot", f"{name}|{day}", payload, at)


def test_dark_launch_line_names_newly_dark_and_newly_lit_entries() -> None:
    records = [
        _dark_snap("garmin", "2026-11-15", registered=True),  # day before the review week
        _dark_snap("jellyfin", "2026-11-15", registered=False),
        _dark_snap("garmin", "2026-11-22", registered=False),
        _dark_snap("jellyfin", "2026-11-22", registered=True),
    ]
    assert _review(records).dark_launch_line == (
        "Built, not running: newly dark garmin; no longer dark jellyfin"
    )


def test_dark_launch_line_omitted_when_the_dark_set_is_unchanged() -> None:
    records = [
        _dark_snap("garmin", "2026-11-15", registered=False),
        _dark_snap("garmin", "2026-11-22", registered=False),
        _dark_snap("jellyfin", "2026-11-15", registered=True),
        _dark_snap("jellyfin", "2026-11-22", registered=True),
    ]
    assert _review(records).dark_launch_line is None
    assert _review([]).dark_launch_line is None


def test_dark_launch_line_needs_a_snapshot_from_before_the_week_and_ignores_parked() -> None:
    first = [_dark_snap("garmin", "2026-11-22", registered=False)]
    assert _review(first).dark_launch_line is None  # nothing to compare with yet
    parked = [
        _dark_snap("jellyfin", "2026-11-15", registered=False),
        _dark_snap("jellyfin", "2026-11-22", registered=False, parked=True),
    ]
    assert _review(parked).dark_launch_line == "Built, not running: no longer dark jellyfin"
