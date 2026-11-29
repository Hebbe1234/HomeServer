from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from homeserver.core.config import Settings
from homeserver.presence import PresenceChange, away_blocks, indoor_streak

PHONE = "02:00:00:00:00:02"
WATCH = "02:00:00:00:00:03"
TZ = ZoneInfo("Europe/Copenhagen")


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """November 2026, local Copenhagen time (UTC+1), as UTC."""
    return datetime(2026, 11, day, hour, minute, tzinfo=TZ).astimezone(UTC)


def ch(mac: str, online: bool, when: datetime) -> PresenceChange:
    return PresenceChange(mac, online, when)


def test_wifi_sleep_gap_under_grace_is_not_away() -> None:
    changes = [
        ch(PHONE, True, at(20, 8)),
        ch(PHONE, False, at(20, 12, 0)),
        ch(PHONE, True, at(20, 12, 15)),  # 15 min: phone slept
    ]
    assert away_blocks(changes, at(20, 18)) == []


def test_gap_over_grace_but_under_min_away_is_no_block() -> None:
    changes = [
        ch(PHONE, True, at(20, 8)),
        ch(PHONE, False, at(20, 12, 0)),
        ch(PHONE, True, at(20, 12, 25)),
    ]
    assert away_blocks(changes, at(20, 18)) == []


def test_real_walk_is_a_block() -> None:
    changes = [
        ch(PHONE, True, at(20, 8)),
        ch(PHONE, False, at(20, 12, 0)),
        ch(PHONE, True, at(20, 13, 0)),
    ]
    assert away_blocks(changes, at(20, 18)) == [(at(20, 12), at(20, 13))]


def test_ongoing_absence_counts_once_long_enough() -> None:
    changes = [ch(PHONE, True, at(20, 8)), ch(PHONE, False, at(20, 12))]
    assert away_blocks(changes, at(20, 12, 10)) == []
    assert away_blocks(changes, at(20, 12, 45)) == [(at(20, 12), at(20, 12, 45))]


def test_two_devices_home_if_any_online() -> None:
    changes = [
        ch(PHONE, True, at(20, 8)),
        ch(WATCH, True, at(20, 8)),
        ch(PHONE, False, at(20, 12)),  # phone leaves, watch stays on the Wi-Fi
        ch(PHONE, True, at(20, 14)),
    ]
    assert away_blocks(changes, at(20, 18)) == []
    both_gone = [*changes, ch(WATCH, False, at(20, 12, 30)), ch(WATCH, True, at(20, 13, 30))]
    assert away_blocks(both_gone, at(20, 18)) == [(at(20, 12, 30), at(20, 13, 30))]


def test_streak_counts_local_days_since_last_away() -> None:
    changes = [
        ch(PHONE, True, at(20, 8)),
        ch(PHONE, False, at(22, 23, 30)),  # leaves before midnight local...
        ch(PHONE, True, at(23, 0, 30)),  # ...back after: both 22 and 23 are out days
    ]
    s = indoor_streak(changes, at(26, 10), TZ, 30)
    assert s.status == "ok"
    assert s.streak_days == 3
    assert s.last_away_end == at(23, 0, 30)
    assert s.longest_streak_days == 3


def test_utc_late_evening_is_next_local_day() -> None:
    # 23:30 UTC on the 22nd is 00:30 local on the 23rd.
    away_start = datetime(2026, 11, 22, 23, 30, tzinfo=UTC)
    changes = [
        ch(PHONE, True, at(20, 8)),
        ch(PHONE, False, away_start),
        ch(PHONE, True, away_start + timedelta(hours=1)),
    ]
    s = indoor_streak(changes, at(25, 10), TZ, 30)
    assert s.streak_days == 2  # last out day is the 23rd local


def test_today_out_gives_zero_and_longest_in_period() -> None:
    changes = [
        ch(PHONE, True, at(10, 8)),
        ch(PHONE, False, at(15, 12)),
        ch(PHONE, True, at(15, 13)),
        ch(PHONE, False, at(20, 12)),
        ch(PHONE, True, at(20, 13)),
    ]
    s = indoor_streak(changes, at(20, 18), TZ, 30)
    assert s.streak_days == 0
    assert s.longest_streak_days == 5  # 10-14 beats 16-19
    assert s.days_out == 2


def test_no_away_ever_counts_from_first_data() -> None:
    changes = [ch(PHONE, True, at(20, 8))]
    s = indoor_streak(changes, at(24, 10), TZ, 30)
    assert s.status == "ok" and s.streak_days == 4 and s.last_away_end is None


def test_no_changes_is_unknown() -> None:
    assert indoor_streak([], at(24, 10), TZ, 30).status == "unknown"


def test_settings_parse_mac_list() -> None:
    s = Settings(
        database_url="postgresql://u@h/db",
        home_lat=1,
        home_lon=1,
        presence_device_macs=f" {PHONE.upper()}, {WATCH} ,",
    )
    assert s.presence_device_mac_list == [PHONE, WATCH]
    empty = Settings(database_url="postgresql://u@h/db", home_lat=1, home_lon=1)
    assert empty.presence_device_mac_list == []


def test_settings_reject_bad_mac() -> None:
    with pytest.raises(ValueError):
        Settings(
            database_url="postgresql://u@h/db", home_lat=1, home_lon=1, presence_device_macs="nope"
        )
