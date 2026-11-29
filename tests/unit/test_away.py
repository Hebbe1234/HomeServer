from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.away import detect_away

TZ = ZoneInfo("Europe/Copenhagen")
KW = ["ferie", "holiday"]
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


@dataclass(frozen=True)
class Ev:
    summary: str
    start: str
    end: str
    all_day: bool = True


def test_five_day_all_day_ferie_is_one_window() -> None:
    out = detect_away([Ev("Ferie i Rom", "2026-12-10", "2026-12-15")], [], NOW, KW)
    assert len(out) == 1
    w = out[0]
    assert (w.source, w.title) == ("calendar", "Ferie i Rom")
    assert w.start == datetime(2026, 12, 10, tzinfo=TZ).astimezone(UTC)
    assert w.end == datetime(2026, 12, 15, tzinfo=TZ).astimezone(UTC)


def test_single_day_event_is_ignored() -> None:
    assert detect_away([Ev("Ferie", "2026-12-10", "2026-12-11")], [], NOW, KW) == []


def test_non_matching_title_is_ignored_and_match_is_case_insensitive() -> None:
    assert detect_away([Ev("Konference", "2026-12-10", "2026-12-15")], [], NOW, KW) == []
    assert len(detect_away([Ev("HOLIDAY", "2026-12-10", "2026-12-12")], [], NOW, KW)) == 1


def test_timed_multi_day_event_counts() -> None:
    e = Ev("Ferie", "2026-12-10T18:00:00+01:00", "2026-12-11T09:00:00+01:00", False)
    assert len(detect_away([e], [], NOW, KW)) == 1  # touches two local days
    short = Ev("Ferie", "2026-12-10T08:00:00+01:00", "2026-12-10T17:00:00+01:00", False)
    assert detect_away([short], [], NOW, KW) == []


def test_presence_block_needs_enough_hours() -> None:
    s = datetime(2026, 11, 28, 8, tzinfo=UTC)
    long_ = detect_away([], [(s, s + timedelta(hours=40))], NOW, KW)
    assert [(w.source, w.start) for w in long_] == [("presence", s)]
    assert detect_away([], [(s, s + timedelta(hours=35))], NOW, KW) == []


def test_ongoing_presence_block_is_capped_at_now() -> None:
    s = NOW - timedelta(hours=50)
    (w,) = detect_away([], [(s, NOW + timedelta(hours=1))], NOW, KW)
    assert w.end == NOW


def test_overlaps_merge_and_keep_title() -> None:
    e = Ev("Ferie", "2026-12-02", "2026-12-06")
    s = datetime(2026, 12, 5, tzinfo=UTC)
    (w,) = detect_away([e], [(s, s + timedelta(hours=48))], NOW + timedelta(days=9), KW)
    assert w.source == "calendar+presence"
    assert w.title == "Ferie"
    assert w.end == s + timedelta(hours=48)
    assert w.start == datetime(2026, 12, 2, tzinfo=TZ).astimezone(UTC)


def test_disjoint_windows_stay_separate_and_sorted() -> None:
    a = Ev("Ferie", "2026-12-20", "2026-12-23")
    b = Ev("Ferie", "2026-12-02", "2026-12-04")
    assert [w.start.day for w in detect_away([a, b], [], NOW, KW)] == [1, 19]  # UTC midnight shift


def test_dst_change_all_day_spans_local_midnights() -> None:
    # Clocks go forward 2027-03-28: a 3-day event is 71 h but still 3 local days.
    (w,) = detect_away([Ev("Ferie", "2027-03-27", "2027-03-30")], [], NOW, KW)
    assert w.end - w.start == timedelta(hours=71)
