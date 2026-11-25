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


class FakeRepo:
    def __init__(self, records: list[Record], success: dict[str, datetime]) -> None:
        self._records = records
        self._success = success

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
    records: list[Record], week: date | None = None, now: datetime = NOW, fetched: bool = True
):
    success = dict.fromkeys(("garmin", "todoist", "weather"), now) if fetched else {}
    return get_weekly_review(FakeRepo(records, success), SETTINGS, FixedClock(now), week)  # type: ignore[arg-type]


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
