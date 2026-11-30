from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from homeserver.queries import TasteProfile, TasteTitle
from homeserver.quest import (
    DayForecast,
    PastQuest,
    Slot,
    free_slots,
    pick_quests,
)
from homeserver.sources.whats_on.event import Event

TZ = ZoneInfo("Europe/Copenhagen")
NOW = datetime(2026, 12, 7, 9, 0, tzinfo=TZ)  # a Monday


@dataclass(frozen=True)
class Ev:
    start: str
    end: str
    all_day: bool = False
    summary: str = "x"


@dataclass(frozen=True)
class Task:
    due: str | None


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=TZ)


def hours(slots: list[Slot]) -> list[tuple[int, int, int, int]]:
    return [(s.start.day, s.start.hour, s.end.day, s.end.hour) for s in slots]


def test_empty_week_has_evenings_and_weekend_afternoons() -> None:
    slots = free_slots([], [], NOW)
    assert hours(slots) == [
        (7, 18, 7, 22),
        (8, 18, 8, 22),
        (9, 18, 9, 22),
        (10, 18, 10, 22),
        (11, 18, 11, 22),
        (12, 12, 12, 18),
        (13, 12, 13, 18),
    ]


def test_busy_week_leaves_the_right_slots() -> None:
    events = [
        Ev("2026-12-07T17:00:00+01:00", "2026-12-07T23:00:00+01:00"),  # Monday gone
        Ev("2026-12-08T19:00:00+01:00", "2026-12-08T20:00:00+01:00"),  # Tuesday split
        Ev("2026-12-08T19:30:00+01:00", "2026-12-08T20:30:00+01:00"),  # overlaps, merged
        Ev("2026-12-09", "2026-12-10", all_day=True),  # all-day does not block
        Ev("2026-12-12T11:00:00", "2026-12-12T16:30:00"),  # naive means local; leaves 90 min
    ]
    tasks = [Task("2026-12-10T18:00:00"), Task("2026-12-11"), Task(None)]
    slots = free_slots(events, tasks, NOW)
    assert [(s.start, s.end) for s in slots] == [
        (at(8, 18), at(8, 19)),
        (at(8, 20, 30), at(8, 22)),
        (at(9, 18), at(9, 22)),
        (at(10, 19), at(10, 22)),
        (at(11, 18), at(11, 22)),
        (at(12, 16, 30), at(12, 18)),
        (at(13, 12), at(13, 18)),
    ]


def test_slots_start_no_earlier_than_now_and_short_ones_drop() -> None:
    slots = free_slots([], [], at(7, 19, 30))
    assert (slots[0].start, slots[0].end) == (at(7, 19, 30), at(7, 22))
    assert free_slots([], [], at(7, 21, 30), days=1) == []


def ev(title: str, start: datetime, kind: str = "film", venue: str = "Biffen", **kw: Any) -> Event:
    return Event(kind=kind, title=title, venue=venue, start=start, **kw)


SLOTS = [Slot(at(8, 18), at(8, 22)), Slot(at(12, 12), at(12, 18))]


def test_event_inside_slot_beats_event_outside() -> None:
    inside = ev("Inside", at(8, 19))
    outside = ev("Outside", at(8, 23), venue="Other")
    picks = pick_quests(SLOTS, [outside, inside], None, {}, [])
    assert picks is not None
    assert picks.pick.event.title == "Inside"
    assert picks.alternative is None


def test_no_slots_no_quest() -> None:
    assert pick_quests([], [ev("A", at(8, 19))], None, {}, []) is None


def test_same_venue_twice_in_a_row_is_penalised() -> None:
    a = ev("A", at(8, 19), venue="Biffen")
    b = ev("B", at(8, 20), venue="Kunsten", kind="exhibition")
    picks = pick_quests(SLOTS, [a, b], None, {}, [PastQuest("film", "Biffen")])
    assert picks is not None
    assert picks.pick.event.title == "B"
    assert picks.alternative is not None and picks.alternative.event.title == "A"
    assert any("same venue" in r for r in picks.alternative.reasons)
    # Without history the earlier film wins the tie
    first = pick_quests(SLOTS, [a, b], None, {}, [])
    assert first is not None and first.pick.event.title == "A"


def test_rain_removes_outdoor_kinds_but_not_indoor() -> None:
    market = ev("Julemarked", at(12, 13), kind="market", venue="Torvet")
    film = ev("Film", at(12, 14))
    kinds = ("film", "market")
    wet = {date(2026, 12, 12): DayForecast(5, 4.0)}
    dry = {date(2026, 12, 12): DayForecast(6, 0.0)}
    rain = pick_quests(SLOTS, [market, film], None, wet, [], kinds)
    assert rain is not None and rain.pick.event.title == "Film" and rain.alternative is None
    sun = pick_quests(SLOTS, [market, film], None, dry, [], kinds)
    assert sun is not None and sun.pick.event.title == "Julemarked"
    assert "dry and 6 degrees" in sun.pick.reasons
    # Unknown weather also keeps outdoor out; default kinds exclude it anyway
    assert pick_quests(SLOTS, [market], None, {}, [], kinds) is None
    assert pick_quests(SLOTS, [market], None, dry, []) is None


def test_taste_prefers_favourite_film_with_reason() -> None:
    taste = TasteProfile(
        kind="film",
        favourites=[TasteTitle("Perfect Days", 2023, 5.0)],
        disliked=[TasteTitle("Bad One", None, 1.0)],
    )
    fav = ev("Perfect Days (3D)", at(8, 20), venue="Biffen")
    bad = ev("Bad One", at(8, 19), venue="Skraaen")
    other = ev("Other", at(8, 19), venue="Nordkraft")
    picks = pick_quests(SLOTS, [bad, other, fav], taste, {}, [])
    assert picks is not None
    assert picks.pick.event.title == "Perfect Days (3D)"
    assert "you rated Perfect Days 5 stars" in picks.pick.reasons
    assert picks.alternative is not None and picks.alternative.event.title == "Other"


def test_deterministic_for_fixed_inputs() -> None:
    events = [ev(f"F{i}", at(8, 19), venue=f"V{i}") for i in range(4)]
    first = pick_quests(SLOTS, events, None, {}, [])
    assert first == pick_quests(SLOTS, list(reversed(events)), None, {}, [])
    assert first is not None and first.pick.event.title == "F0"
    assert first.pick.event.start.astimezone(UTC).hour == 18


def test_things_already_done_are_never_proposed() -> None:
    done = ev("Dune (3D)", at(8, 19))
    fresh = ev("Alien", at(8, 20), venue="Other")
    picks = pick_quests(SLOTS, [done, fresh], None, {}, [], done_titles=["dune"])
    assert picks is not None
    assert picks.pick.event.title == "Alien"
    assert picks.alternative is None


def test_only_done_things_left_means_no_quest() -> None:
    assert pick_quests(SLOTS, [ev("Dune", at(8, 19))], None, {}, [], done_titles=["dune"]) is None
