import itertools
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from homeserver.pencil import PencilBlock, PencilSettings, PencilTask, pencil_blocks

TZ = ZoneInfo("Europe/Copenhagen")
NOW = datetime(2026, 12, 7, 8, 0, tzinfo=TZ)  # Monday 08:00
MON, TUE = date(2026, 12, 7), date(2026, 12, 8)


def at(day: date, h: int, m: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, h, m, tzinfo=TZ)


def task(tid: str, minutes: int | None = 60, **kw: object) -> PencilTask:
    return PencilTask(id=tid, minutes=minutes, **kw)  # type: ignore[arg-type]


def run(tasks, busy=(), days=3, settings=None):
    return pencil_blocks(tasks, busy, days, settings or PencilSettings(), NOW)


def test_fits_first_gap_at_workday_start() -> None:
    assert run([task("a")]) == [PencilBlock("a", at(MON, 9), at(MON, 10))]


def test_busy_event_pushes_start_with_buffer() -> None:
    out = run([task("a")], busy=[(at(MON, 9), at(MON, 10))])
    assert out == [PencilBlock("a", at(MON, 10, 10), at(MON, 11, 10))]


def test_utc_busy_is_respected() -> None:
    busy = [(at(MON, 9).astimezone(UTC), at(MON, 10).astimezone(UTC))]
    assert run([task("a")], busy=busy)[0].start == at(MON, 10, 10)


def test_no_gap_returns_nothing() -> None:
    busy = [(at(d, 0), at(d, 23, 59)) for d in (MON, TUE, date(2026, 12, 9))]
    assert run([task("a")], busy=busy) == []


def test_long_task_skips_short_gaps() -> None:
    busy = [(at(MON, 11), at(MON, 12))]  # leaves 9:00-10:50 then lunch
    out = run([task("a", 180)], busy=busy)
    assert out == [PencilBlock("a", at(MON, 13), at(MON, 16))]


def test_task_longer_than_any_gap_is_skipped() -> None:
    assert run([task("a", 600)]) == []


def test_lunch_and_evening_excluded() -> None:
    out = run(
        [task("a", 120), task("b", 120), task("c", 120)], settings=PencilSettings(max_per_day=9)
    )
    for b in out:
        assert not (b.start < at(b.start.date(), 13) and b.end > at(b.start.date(), 12))
        assert b.end <= at(b.end.date(), 17)


def test_commute_window_excluded() -> None:
    s = PencilSettings(commute=((at(MON, 9), at(MON, 9, 45)),))
    assert run([task("a")], settings=s)[0].start == at(MON, 9, 55)


def test_overdue_first_then_due_then_priority() -> None:
    tasks = [
        task("late", due=date(2026, 12, 20)),
        task("overdue", due=date(2026, 12, 1)),
        task("soon", due=date(2026, 12, 9)),
        task("nodue", priority=9),
    ]
    out = run(tasks, settings=PencilSettings(max_per_day=9))
    assert [b.task_id for b in out] == ["overdue", "soon", "late", "nodue"]


def test_priority_breaks_due_tie() -> None:
    tasks = [task("lo", due=MON, priority=1), task("hi", due=MON, priority=3)]
    assert run(tasks)[0].task_id == "hi"


def test_per_day_cap_spills_to_next_day() -> None:
    out = run([task("a"), task("b"), task("c")])
    assert [b.start.date() for b in out] == [MON, MON, TUE]


def test_soft_day_halves_cap() -> None:
    out = run([task("a"), task("b")], settings=PencilSettings(soft_days=frozenset({MON})))
    assert [b.start.date() for b in out] == [MON, TUE]


def test_graveyard_skips_slot_postponed_three_times() -> None:
    s = PencilSettings(postponed={("a", 0, 9): 3})  # task a, Monday, 09h
    out = run([task("a")], settings=s)
    assert out[0].start == at(MON, 10)
    ok = PencilSettings(postponed={("a", 0, 9): 2})
    assert run([task("a")], settings=ok)[0].start == at(MON, 9)


@pytest.mark.parametrize(
    "kw",
    [{"done": True}, {"hidden": True}, {"minutes": None}, {"minutes": 0}],
)
def test_ineligible_tasks_ignored(kw: dict[str, object]) -> None:
    base: dict[str, object] = {"minutes": 60}
    base.update(kw)
    assert run([PencilTask(id="x", **base)]) == []  # type: ignore[arg-type]


def test_weekend_skipped() -> None:
    sat = datetime(2026, 12, 12, 8, tzinfo=TZ)
    out = pencil_blocks([task("a")], [], 2, PencilSettings(), sat)
    assert out == []


def test_now_clips_start() -> None:
    now = datetime(2026, 12, 7, 9, 32, tzinfo=TZ)
    out = pencil_blocks([task("a")], [], 1, PencilSettings(), now)
    assert out[0].start == at(MON, 9, 35)  # clipped to now, rounded up to 5 min
    assert out[0].start >= now


def test_no_overlap_with_busy_or_buffer_and_deterministic() -> None:
    busy = [(at(MON, 10), at(MON, 11)), (at(TUE, 9, 30), at(TUE, 10))]
    tasks = [task(str(i), 30 + 15 * i, due=MON + timedelta(days=i)) for i in range(5)]
    s = PencilSettings(max_per_day=5)
    first = run(tasks, busy, settings=s)
    assert first == run(list(reversed(tasks)), busy, settings=s)
    buf = timedelta(minutes=s.buffer_min)
    for b in first:
        for bs, be in busy:
            assert b.end + buf <= bs or b.start >= be + buf
    for x, y in itertools.pairwise(first):
        pair = sorted([x, y], key=lambda p: p.start)
        assert pair[0].end + buf <= pair[1].start
