from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.company import (
    MealEvent,
    dedupe,
    hash_mac,
    shared_meals,
    visits,
)
from homeserver.presence import PresenceChange

TZ = ZoneInfo("Europe/Copenhagen")
SECRET = "s3cret"  # noqa: S105
NOW = datetime(2026, 12, 12, 23, 59, tzinfo=TZ)


def at(h: int, m: int = 0, day: int = 11) -> datetime:
    return datetime(2026, 12, day, h, m, tzinfo=TZ)


def run(guest: list[PresenceChange], owner, known=(), devices=("aa:01",)):
    return visits(devices, guest, owner, known, NOW, TZ, SECRET)


def on(mac: str, start: datetime, end: datetime) -> list[PresenceChange]:
    return [PresenceChange(mac, True, start), PresenceChange(mac, False, end)]


OWNER_ALL_EVENING = [(at(16), at(23, 30))]


def test_visit_of_90_minutes_counts() -> None:
    v = run(on("aa:01", at(18), at(19, 30)), OWNER_ALL_EVENING)
    assert len(v) == 1 and v[0].minutes == 90 and v[0].day == at(18).date()


def test_80_minutes_not_counted() -> None:
    assert run(on("aa:01", at(18), at(19, 20)), OWNER_ALL_EVENING) == []


def test_owner_away_no_visit() -> None:
    assert run(on("aa:01", at(18), at(21)), [(at(8), at(16))]) == []


def test_only_overlap_with_owner_counts() -> None:
    assert run(on("aa:01", at(18), at(21)), [(at(16), at(19))]) == []


def test_outside_evening_window_not_counted() -> None:
    assert run(on("aa:01", at(14), at(16, 30)), OWNER_ALL_EVENING) == []
    # 22:00-24:00 only 60 minutes inside the window
    assert run(on("aa:01", at(22), at(23, 59)), [(at(16), at(23, 59))]) == []


def test_known_device_ignored() -> None:
    assert run(on("aa:01", at(18), at(21)), OWNER_ALL_EVENING, known={"AA:01"}) == []


def test_short_dropout_bridged_by_grace() -> None:
    ch = on("aa:01", at(18), at(18, 40)) + on("aa:01", at(18, 55), at(19, 40))
    assert len(run(ch, OWNER_ALL_EVENING)) == 1


def test_long_dropout_splits() -> None:
    ch = on("aa:01", at(18), at(18, 50)) + on("aa:01", at(19, 30), at(20, 20))
    assert run(ch, OWNER_ALL_EVENING) == []


def test_randomised_mac_is_new_guest_and_counts_stay_right() -> None:
    ch = on("aa:01", at(18), at(20)) + on(
        "bb:02",
        at(18, 5),
        at(20, 5),
    )
    ch += on("cc:03", at(18, 5, day=12), at(20, 5, day=12))
    v = run(
        ch,
        [*OWNER_ALL_EVENING, (at(16, day=12), at(23, 30, day=12))],
        devices=("aa:01", "bb:02", "cc:03"),
    )
    assert len(v) == 3 and len({x.guest_hash for x in v}) == 3
    days = dedupe(v, [], TZ)
    assert [d.evenings_with_company for d in days] == [True, True]


def test_hash_never_raw_and_stable() -> None:
    h = hash_mac("AA:BB:CC:DD:EE:FF", SECRET)
    assert h == hash_mac("aa:bb:cc:dd:ee:ff", SECRET)
    assert "aa:bb" not in h and h != "aa:bb:cc:dd:ee:ff"
    assert h != hash_mac("aa:bb:cc:dd:ee:ff", "other")
    v = run(on("aa:01", at(18), at(20)), OWNER_ALL_EVENING)
    assert "aa:01" not in repr(v)


def ev(start: datetime, end: datetime, **kw) -> MealEvent:
    kw.setdefault("other_attendees", 1)
    return MealEvent(start, end, **kw)


def test_meal_windows() -> None:
    assert len(shared_meals([ev(at(12), at(13))], TZ)) == 1
    assert len(shared_meals([ev(at(13, 20), at(14))], TZ)) == 1
    assert shared_meals([ev(at(13, 30), at(14))], TZ) == []
    assert len(shared_meals([ev(at(20), at(22))], TZ)) == 1
    assert shared_meals([ev(at(21), at(22))], TZ) == []


def test_keywords_outside_windows() -> None:
    assert len(shared_meals([ev(at(15), at(16), title="Kaffe på Café Nord")], TZ)) == 1
    assert len(shared_meals([ev(at(15), at(16), location="Restaurant X")], TZ)) == 1
    assert len(shared_meals([ev(at(15), at(16), title="MIDDAG")], TZ)) == 1
    assert shared_meals([ev(at(15), at(16), title="Standup")], TZ) == []


def test_solo_declined_all_day_skipped() -> None:
    assert shared_meals([ev(at(12), at(13), other_attendees=0)], TZ) == []
    assert shared_meals([ev(at(12), at(13), declined=True)], TZ) == []
    assert shared_meals([ev(at(0), at(23, 59), all_day=True, title="middag")], TZ) == []


def test_dedupe_meal_overlapping_visit_counts_once() -> None:
    v = run(on("aa:01", at(18), at(21)), OWNER_ALL_EVENING)
    m = shared_meals([ev(at(18, 30), at(20), title="Middag")], TZ)
    (d,) = dedupe(v, m, TZ)
    assert d.evenings_with_company and d.shared_meals == 0 and d.visit_minutes == 180


def test_meals_without_visit() -> None:
    m = shared_meals([ev(at(12), at(13)), ev(at(18), at(20))], TZ)
    (d,) = dedupe([], m, TZ)
    assert d.shared_meals == 2 and d.evenings_with_company and d.visit_minutes == 0


def test_lunch_alone_is_not_an_evening() -> None:
    m = shared_meals([ev(at(12), at(13))], TZ)
    (d,) = dedupe([], m, TZ)
    assert not d.evenings_with_company and d.shared_meals == 1


def test_utc_inputs_handled() -> None:
    s = at(18).astimezone(UTC)
    assert len(run(on("aa:01", s, s + timedelta(minutes=95)), OWNER_ALL_EVENING)) == 1
