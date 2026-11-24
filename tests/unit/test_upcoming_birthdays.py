from datetime import UTC, datetime

from homeserver.core.config import Settings
from homeserver.queries import upcoming_birthdays
from homeserver.store.repo import GiftIdea, Person
from tests.helpers import FixedClock

CREATED = datetime(2020, 1, 1, tzinfo=UTC)


class StubRepo:
    def __init__(self, people: list[Person], gifts: list[GiftIdea] | None = None) -> None:
        self.people = people
        self.gifts = gifts or []

    def list_people(self) -> list[Person]:
        return self.people

    def list_gift_ideas(self, person_id: int) -> list[GiftIdea]:
        return [g for g in self.gifts if g.person_id == person_id]


def person(pid: int, name: str, month: int, day: int, year: int | None = None, notes=None):
    return Person(pid, name, month, day, year, notes, CREATED)


def run(people, now, gifts=None, within_days=14, tz="Europe/Copenhagen"):
    settings = Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0, timezone=tz)
    return upcoming_birthdays(
        StubRepo(people, gifts),  # type: ignore[arg-type]
        settings,
        FixedClock(now),
        within_days=within_days,
    )


NOON = datetime(2026, 6, 10, 12, 0, tzinfo=UTC)


def test_empty() -> None:
    assert run([], NOON) == []


def test_today_is_zero_days_and_turning() -> None:
    [r] = run([person(1, "Ann", 6, 10, 1990, "likes tea")], NOON)
    assert (r.name, r.days_until, r.turning, r.notes) == ("Ann", 0, 36, "likes tea")
    assert (r.month, r.day) == (6, 10)


def test_tomorrow_and_sorting() -> None:
    res = run([person(1, "B", 6, 12), person(2, "A", 6, 11), person(3, "C", 6, 10)], NOON)
    assert [(r.name, r.days_until) for r in res] == [("C", 0), ("A", 1), ("B", 2)]


def test_edge_of_window() -> None:
    res = run([person(1, "In", 6, 24), person(2, "Out", 6, 25)], NOON)
    assert [r.name for r in res] == ["In"]
    assert res[0].days_until == 14


def test_unknown_year_has_no_turning() -> None:
    [r] = run([person(1, "X", 6, 11)], NOON)
    assert r.turning is None


def test_year_rollover() -> None:
    now = datetime(2026, 12, 28, 12, tzinfo=UTC)
    [r] = run([person(1, "J", 1, 2, 2000)], now)
    assert r.days_until == 5
    assert r.turning == 27
    assert r.date.isoformat() == "2027-01-02"


def test_feb29_non_leap_shown_on_feb28() -> None:
    now = datetime(2027, 2, 20, 12, tzinfo=UTC)
    [r] = run([person(1, "L", 2, 29, 2000)], now)
    assert r.days_until == 8
    assert r.date.isoformat() == "2027-02-28"
    assert r.turning == 27


def test_feb29_leap_year() -> None:
    now = datetime(2028, 2, 20, 12, tzinfo=UTC)
    [r] = run([person(1, "L", 2, 29, 2000)], now)
    assert r.date.isoformat() == "2028-02-29"
    assert r.days_until == 9
    assert r.turning == 28


def test_past_birthday_this_year_not_included() -> None:
    assert run([person(1, "P", 6, 9)], NOON) == []


def test_timezone_near_midnight() -> None:
    # 23:30 UTC on 9 Jun is already 10 Jun in Copenhagen (UTC+2)
    now = datetime(2026, 6, 9, 23, 30, tzinfo=UTC)
    [r] = run([person(1, "T", 6, 10)], now)
    assert r.days_until == 0
    assert run([person(1, "T", 6, 10)], now, tz="UTC")[0].days_until == 1


def test_open_gift_ideas_only() -> None:
    gifts = [
        GiftIdea(1, 1, "book", CREATED, False),
        GiftIdea(2, 1, "socks", CREATED, True),
        GiftIdea(3, 2, "other", CREATED, False),
    ]
    [r] = run([person(1, "G", 6, 11)], NOON, gifts)
    assert r.gift_ideas == ["book"]
