from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from homeserver.light import CloudHour, FreeBusy, best_light, daylight_windows, overlap_minutes
from homeserver.sources.base import Record

TZ = ZoneInfo("Europe/Copenhagen")


def utc(h: int, m: int = 0) -> datetime:
    return datetime(2026, 12, 1, h, m, tzinfo=UTC)


SUNRISE, SUNSET = utc(7, 33), utc(14, 44)  # 08:33-15:44 local (CET)
NOW = utc(6, 0)


def clouds(*pcts: float, first: int = 7) -> list[CloudHour]:
    return [CloudHour(utc(first + i), p) for i, p in enumerate(pcts)]


def test_picks_the_least_cloudy_free_stretch() -> None:
    hours = clouds(90, 80, 35, 60, 70, 90, 90, 90)  # 07..14 UTC
    busy = [FreeBusy(utc(8), utc(9, 40))]  # 09:00-10:40 local... leaves 09:40-10:00 UTC free
    r = best_light(hours, busy, SUNRISE, SUNSET, NOW, TZ)
    assert r is not None
    assert r.starts_at == utc(9, 40)
    assert r.ends_at == utc(10)
    assert r.cloud_pct == 35
    assert r.free_minutes == 20
    assert r.text == "Best light: 10:40-11:00, 35% cloud, 20 free minutes"


def test_ties_prefer_the_longer_stretch_then_the_earlier() -> None:
    hours = clouds(50, 50, 50, 50)
    busy = [FreeBusy(utc(8, 0), utc(8, 30)), FreeBusy(utc(9, 40), utc(14, 44))]
    r = best_light(hours, busy, SUNRISE, SUNSET, NOW, TZ)
    assert r is not None
    # 07:33-08:00 (27 min) and 08:30-09:00 (30 min) and 09:00-09:40 (40 min); 40 wins.
    assert (r.starts_at, r.ends_at) == (utc(9), utc(9, 40))
    again = best_light(hours, busy, SUNRISE, SUNSET, NOW, TZ)
    assert again == r


def test_equal_ties_pick_the_earliest() -> None:
    hours = clouds(50, 50, 50)
    busy = [FreeBusy(utc(7, 48), utc(8, 30)), FreeBusy(utc(8, 45), utc(14, 44))]
    r = best_light(hours, busy, SUNRISE, SUNSET, NOW, TZ)
    assert r is not None
    assert (r.starts_at, r.ends_at) == (utc(7, 33), utc(7, 48))  # 15 min, same as 08:30-08:45


def test_ignores_the_past_and_gaps_under_fifteen_minutes() -> None:
    hours = clouds(10, 10, 10, 10, 10, 10, 10, 10)
    busy = [FreeBusy(utc(7, 45), utc(14, 40))]
    r = best_light(hours, busy, SUNRISE, SUNSET, utc(7, 40), TZ)
    assert r is None  # 07:40-07:45 and 14:40-14:44 are too short


def test_no_free_slot_returns_none() -> None:
    assert best_light(clouds(10, 10), [FreeBusy(utc(0), utc(23))], SUNRISE, SUNSET, NOW, TZ) is None


def test_hours_without_cloud_data_rank_last_and_omit_cloud() -> None:
    hours = clouds(80, first=9)  # only 09:00-10:00 UTC known
    busy = [FreeBusy(utc(8, 30), utc(9)), FreeBusy(utc(10), utc(14, 44))]
    r = best_light(hours, busy, SUNRISE, SUNSET, NOW, TZ)
    assert r is not None
    assert r.cloud_pct == 80
    assert r.starts_at == utc(9)
    unknown = best_light([], [], SUNRISE, SUNSET, utc(14, 0), TZ)
    assert unknown is not None
    assert unknown.cloud_pct is None
    assert "cloud" not in unknown.text


def test_overlap_counts_only_the_part_inside_daylight() -> None:
    day = [(utc(7, 33), utc(14, 44))]
    away = [
        (utc(5), utc(8)),  # 27 min inside (07:33-08:00)
        (utc(10), utc(11)),  # 60 min fully inside
        (utc(14, 30), utc(18)),  # 14 min inside
        (utc(16), utc(17)),  # night: nothing
    ]
    assert overlap_minutes(away, day) == 27 + 60 + 14


def test_overlap_of_disjoint_or_empty_inputs_is_zero() -> None:
    assert overlap_minutes([(utc(1), utc(2))], [(utc(3), utc(4))]) == 0
    assert overlap_minutes([], [(utc(3), utc(4))]) == 0
    assert overlap_minutes([(utc(1), utc(2))], []) == 0


def test_daylight_windows_take_the_newest_record_per_local_day() -> None:
    def rec(at: datetime, set_h: int) -> Record:
        daily = [
            {
                "date": "2026-12-01",
                "sunrise": "2026-12-01T07:33:00+00:00",
                "sunset": f"2026-12-01T{set_h}:44:00+00:00",
                "daylight_seconds": 1,
            },
            {"sunrise": "bad"},
        ]
        return Record("weather", "current", at.isoformat(), {"daily": daily}, at)

    got = daylight_windows([rec(utc(9), 14), rec(utc(5), 13)], TZ, utc(0).date(), utc(0).date())
    assert got == [(utc(7, 33), utc(14, 44))]
    assert (
        daylight_windows([rec(utc(5), 13)], TZ, utc(0).date().replace(day=2), utc(0).date()) == []
    )
