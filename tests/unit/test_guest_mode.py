from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.guest_mode import (
    GuestEvent,
    ManualGuest,
    default_until,
    guest_active,
    parse_keywords,
)

TZ = ZoneInfo("Europe/Copenhagen")
KW = ("gæster", "fødselsdag", "middag hos os")
NOW = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)


def ev(title: str, start_h: float, end_h: float) -> GuestEvent:
    return GuestEvent(title, NOW + timedelta(hours=start_h), NOW + timedelta(hours=end_h))


def test_nothing_is_inactive() -> None:
    s = guest_active(NOW, None, [], KW)
    assert (s.active, s.reason, s.until) == (False, None, None)


def test_manual_on_until_expiry() -> None:
    until = NOW + timedelta(hours=3)
    s = guest_active(NOW, ManualGuest(True, until), [], KW)
    assert (s.active, s.reason, s.until) == (True, "manual", until)
    assert not guest_active(until, ManualGuest(True, until), [], KW).active
    assert not guest_active(until + timedelta(hours=1), ManualGuest(True, until), [], KW).active


def test_default_until_is_next_0400_local() -> None:
    # 11:00 local on 12 Dec -> 04:00 local on 13 Dec = 03:00 UTC
    assert default_until(NOW, TZ) == datetime(2026, 12, 13, 3, 0, tzinfo=UTC)
    # 02:00 local -> 04:00 the same morning
    early = datetime(2026, 12, 12, 1, 0, tzinfo=UTC)
    assert default_until(early, TZ) == datetime(2026, 12, 12, 3, 0, tzinfo=UTC)
    # exactly 04:00 -> the next one
    at4 = datetime(2026, 12, 12, 3, 0, tzinfo=UTC)
    assert default_until(at4, TZ) == datetime(2026, 12, 13, 3, 0, tzinfo=UTC)


def test_calendar_keyword_case_insensitive_from_one_hour_before() -> None:
    e = ev("Fødselsdag Emma", 1, 4)
    assert not guest_active(NOW, None, [ev("Fødselsdag Emma", 1.01, 4)], KW).active
    s = guest_active(NOW, None, [ev("FØDSELSDAG emma", 1, 4)], KW)
    assert (s.active, s.reason, s.until) == (True, "calendar", e.end)


def test_calendar_ends_at_event_end() -> None:
    e = ev("Gæster", -3, 0)
    assert not guest_active(NOW, None, [e], KW).active
    assert guest_active(NOW - timedelta(seconds=1), None, [e], KW).active


def test_non_matching_title_ignored() -> None:
    assert not guest_active(NOW, None, [ev("Tandlæge", -1, 1)], KW).active


def test_empty_keywords_disable_calendar() -> None:
    assert not guest_active(NOW, None, [ev("Gæster", -1, 1)], ()).active


def test_manual_wins_over_calendar() -> None:
    until = NOW + timedelta(hours=5)
    s = guest_active(NOW, ManualGuest(True, until), [ev("Gæster", -1, 1)], KW)
    assert s.reason == "manual"


def test_manual_off_suppresses_calendar_until_expiry() -> None:
    until = NOW + timedelta(hours=5)
    assert not guest_active(NOW, ManualGuest(False, until), [ev("Gæster", -1, 1)], KW).active
    assert guest_active(until, ManualGuest(False, until), [ev("Gæster", -1, 1)], KW).active is False
    later = until + timedelta(hours=1)
    assert guest_active(later, ManualGuest(False, until), [ev("Gæster", 5, 9)], KW).active


def test_latest_ending_calendar_event_wins() -> None:
    s = guest_active(NOW, None, [ev("Gæster", -1, 2), ev("Fødselsdag", -1, 6)], KW)
    assert s.until == NOW + timedelta(hours=6)


def test_parse_keywords() -> None:
    assert parse_keywords(" Gæster, ,Fødselsdag ") == ("gæster", "fødselsdag")
    assert parse_keywords("") == ()
