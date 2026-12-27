from datetime import date

from homeserver.core.config import Settings
from homeserver.daykind import DayKind, DayKindEntry
from homeserver.fresh_start import (
    GoalActivity,
    landmarks,
    lapsed_items,
    pick_offer,
)
from homeserver.rhythms import Rhythm

TODAY = date(2026, 12, 23)  # Wednesday
S = Settings(database_url="postgresql://x/x", home_lat=57.0, home_lon=10.0)


def goal(last: date | None, **kw: object) -> GoalActivity:
    base: dict[str, object] = dict(  # noqa: C408
        name="Run",
        target=100.0,
        progress=20.0,
        start=date(2026, 1, 1),
        end=date(2026, 12, 31),
        last_progress=last,
    )
    base.update(kw)
    return GoalActivity(**base)  # type: ignore[arg-type]


def rhythm(ratio: float, typical: float = 30.0) -> Rhythm:
    return Rhythm("Haircut", typical, date(2026, 10, 1), ratio, "calendar", "haircut")


def test_goal_one_missed_entry_is_nothing() -> None:
    assert lapsed_items([goal(date(2026, 12, 10))], [], TODAY, S) == []  # 13 days


def test_goal_lapsed_after_threshold() -> None:
    items = lapsed_items([goal(date(2026, 12, 9))], [], TODAY, S)  # 14 days
    assert [(i.kind, i.name, i.days) for i in items] == [("goal", "Run", 14)]
    assert items[0].restart_target == 40.0  # half of the 80 remaining


def test_goal_finished_or_out_of_period_ignored() -> None:
    assert lapsed_items([goal(None, progress=100.0)], [], TODAY, S) == []
    assert lapsed_items([goal(None, end=date(2026, 12, 1))], [], TODAY, S) == []


def test_goal_without_entries_counts_from_start() -> None:
    assert len(lapsed_items([goal(None, start=date(2026, 12, 1))], [], TODAY, S)) == 1


def test_rhythm_threshold() -> None:
    assert lapsed_items([], [rhythm(1.4)], TODAY, S) == []
    items = lapsed_items([], [rhythm(1.6)], TODAY, S)
    assert items[0].kind == "rhythm"
    assert items[0].restart_target == 15.0


def test_most_lapsed_first() -> None:
    items = lapsed_items([goal(date(2026, 12, 9))], [rhythm(3.0)], TODAY, S)
    assert [i.kind for i in items] == ["rhythm", "goal"]


def test_landmark_kinds() -> None:
    bd = [("Sam", date(2026, 12, 25))]
    kinds = {(m.kind, m.day) for m in landmarks(date(2026, 12, 28), bd, [], horizon_days=7)}
    assert ("week", date(2026, 12, 28)) in kinds
    assert ("month", date(2027, 1, 1)) not in kinds  # the year wins
    feb = {(m.kind, m.day) for m in landmarks(date(2027, 1, 28), [], [], horizon_days=7)}
    assert ("month", date(2027, 2, 1)) in feb
    assert ("year", date(2027, 1, 1)) in kinds
    assert ("birthday", date(2026, 12, 25)) not in kinds  # past
    ms = landmarks(TODAY, bd, [], horizon_days=7)
    assert ("birthday", date(2026, 12, 25)) in {(m.kind, m.day) for m in ms}


def test_landmark_after_break() -> None:
    kinds = [
        DayKindEntry(date(2026, 12, 24), DayKind.HOLIDAY, "Juleaften"),
        DayKindEntry(date(2026, 12, 25), DayKind.HOLIDAY, "Juledag"),
        DayKindEntry(date(2026, 12, 26), DayKind.HOLIDAY, "2. juledag"),
        DayKindEntry(date(2026, 12, 27), DayKind.WEEKEND, None),
        DayKindEntry(date(2026, 12, 28), DayKind.WORKDAY, None),
    ]
    ms = landmarks(date(2026, 12, 23), [], kinds, horizon_days=7)
    assert any(m.kind == "break" and m.day == date(2026, 12, 28) for m in ms)


def test_pick_offer_label_and_target() -> None:
    offer = pick_offer([goal(date(2026, 12, 1))], [], date(2026, 12, 23), [], [], S)
    assert offer is not None
    assert offer.landmark.label == "Monday is a clean page"
    assert offer.landmark.day == date(2026, 12, 28)
    assert offer.item.name == "Run"
    assert not offer.visible


def test_pick_offer_nothing_without_landmark_or_item() -> None:
    g = [goal(date(2026, 12, 1))]
    assert pick_offer(g, [], TODAY, [], [], S, horizon_days=2) is None  # Monday is 5 days away
    assert pick_offer([], [], TODAY, [], [], S) is None  # nothing lapsed


def test_pick_offer_one_per_week() -> None:
    g = [goal(date(2026, 12, 1))]
    # last offered for another landmark 3 days before the Monday landmark
    assert pick_offer(g, [], TODAY, [], [], S, last_offered=date(2026, 12, 25)) is None
    # same landmark keeps showing
    assert pick_offer(g, [], TODAY, [], [], S, last_offered=date(2026, 12, 28)) is not None
    # an old offer does not block
    assert pick_offer(g, [], TODAY, [], [], S, last_offered=date(2026, 12, 1)) is not None


def test_visible_on_landmark_day_and_day_after() -> None:
    g = [goal(date(2026, 12, 1))]
    monday = date(2026, 12, 28)
    assert pick_offer(g, [], monday, [], [], S).visible  # type: ignore[union-attr]
    tue = pick_offer(g, [], date(2026, 12, 29), [], [], S)
    assert tue is not None and tue.visible
    wed = pick_offer(g, [], date(2026, 12, 30), [], [], S)
    assert wed is not None and wed.landmark.day == date(2027, 1, 1)
