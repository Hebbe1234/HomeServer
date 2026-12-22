from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.pencil import SEALED_LABEL, sealed_block
from homeserver.sealed import free_evenings, pick
from homeserver.sources.whats_on.event import Event

TZ = ZoneInfo("Europe/Copenhagen")
TODAY = date(2026, 12, 1)  # a Tuesday


@dataclass(frozen=True)
class Ev:
    start: str
    end: str
    all_day: bool = False
    summary: str = "x"


def at(day: int, hour: int = 19) -> datetime:
    return datetime(2026, 12, day, hour, tzinfo=TZ)


def event(title: str, day: int, venue: str = "V", kind: str = "film", hour: int = 19) -> Event:
    return Event(kind=kind, title=title, venue=venue, start=at(day, hour), end=None, url=None)


def test_calendar_item_and_heavy_morning_remove_evenings() -> None:
    cal = [
        Ev("2026-12-02T18:30:00+01:00", "2026-12-02T20:00:00+01:00"),  # evening of the 2nd
        Ev("2026-12-04T08:00:00+01:00", "2026-12-04T09:00:00+01:00"),  # heavy morning after 3rd
        Ev("2026-12-05", "2026-12-06", all_day=True),  # all-day on the 5th
        Ev("2026-12-06T11:00:00+01:00", "2026-12-06T12:00:00+01:00"),  # late morning is fine
    ]
    days = [s.start.day for s in free_evenings(cal, TODAY, days=6, tz=TZ)]
    assert days == [1, 4, 6]


def test_best_fit_with_two_alternatives_and_reveal_two_hours_before() -> None:
    evenings = free_evenings([Ev("2026-12-02T18:00:00+01:00", "2026-12-02T21:00:00+01:00")], TODAY)
    events = [
        event("Skipped", 2),  # evening busy
        event("Cheap", 3, venue="A"),
        event("Other", 4, venue="B", kind="concert"),
        event("Third", 5, venue="C", kind="theatre"),
        event("Fourth", 6, venue="D", kind="exhibition"),
    ]
    picked = pick(events, evenings, TODAY, tz=TZ)
    assert picked is not None
    titles = [picked.pick.event.title] + [q.event.title for q in picked.alternatives]
    assert "Skipped" not in titles
    assert len(picked.alternatives) == 2
    assert picked.evening == picked.pick.event.start.astimezone(TZ).date()
    assert picked.reveal_at == picked.pick.event.start - timedelta(hours=2)


def test_no_candidates_gives_none() -> None:
    cal = [Ev("2026-12-03T18:00:00+01:00", "2026-12-03T21:00:00+01:00")]
    evenings = free_evenings(cal, TODAY, days=3, tz=TZ)  # 1, 2 free
    assert pick([event("Late", 3)], evenings, TODAY, tz=TZ) is None
    assert pick([], evenings, TODAY, tz=TZ) is None


def test_pick_ignores_past_evenings() -> None:
    evenings = free_evenings([], date(2026, 11, 29), days=5, tz=TZ)
    assert pick([event("Old", 30)], evenings, TODAY, tz=TZ) is None


def test_sealed_block_has_fixed_label_and_no_title() -> None:
    start = datetime(2026, 12, 3, 18, tzinfo=UTC)
    block = sealed_block("7", start, start + timedelta(hours=2))
    assert block.hidden
    assert block.label == SEALED_LABEL
    assert "7" in block.task_id and "Dune" not in repr(block)


def test_kind_bonus_counts_ratings_and_ignores_swapped_evenings() -> None:
    from homeserver.sealed import kind_bonus

    assert kind_bonus([("film", 3, False), ("film", 3, False)]) == {"film": 2.0}  # capped
    assert kind_bonus([("concert", 1, False)]) == {"concert": -1.0}
    assert kind_bonus([("film", 2, False)]) == {}  # a middling rating changes nothing
    assert kind_bonus([("film", 3, True)]) == {}  # swapped in by the owner: no taste effect


def test_a_liked_kind_wins_a_close_call() -> None:
    from homeserver.sealed import kind_bonus

    evenings = free_evenings([], TODAY)
    events = [event("Film", 3, venue="A"), event("Gig", 4, venue="B", kind="concert")]
    plain = pick(events, evenings, TODAY, tz=TZ)
    liked = pick(events, evenings, TODAY, tz=TZ, kind_bonus=kind_bonus([("concert", 3, False)] * 2))
    assert plain is not None and liked is not None
    assert liked.pick.event.title == "Gig"
