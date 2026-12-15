from datetime import UTC, datetime

import pytest

from homeserver.unblock import (
    OpenIssue,
    UnblockItem,
    build_items,
    classify,
    estimate_minutes,
    rank,
    total_line,
    unlocks,
)

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def issue(
    n: int, title: str, body: str = "", labels: tuple[str, ...] = (), day: int = 1
) -> OpenIssue:
    return OpenIssue(n, title, body, labels, datetime(2026, 12, day, tzinfo=UTC))


@pytest.mark.parametrize(
    ("body", "minutes"),
    [
        ("", 5),
        ("no steps", 5),
        ("- [ ] one", 5),
        ("- [ ] a\n- [x] b\n1. c\n2) d", 20),
        ("\n".join(f"{i}. step" for i in range(1, 30)), 60),
    ],
)
def test_estimate_minutes(body: str, minutes: int) -> None:
    assert estimate_minutes(body) == minutes


@pytest.mark.parametrize(
    ("title", "kind"),
    [
        ("Human: decide whether to keep X", "decision"),
        ("human: Decide on Y", "decision"),
        ("Human: create a token", "task"),
        ("Remote access: set up Tailscale", "task"),
    ],
)
def test_classify(title: str, kind: str) -> None:
    assert classify(title) == kind


def test_unlocks_dependents_and_non_human_siblings() -> None:
    me = issue(10, "me", "Part of #1", ("needs-human",))
    open_ = [
        me,
        issue(11, "dep", "Depends on #10, #12"),
        issue(12, "sibling", "Part of #1"),
        issue(13, "human sibling", "Part of #1", ("needs-human",)),
        issue(14, "other epic", "Part of #2"),
        issue(15, "dep and sibling", "Part of #1\nDepends on #10"),
    ]
    assert unlocks(me, open_) == ["dep", "sibling", "dep and sibling"]


def _fixture() -> tuple[list[OpenIssue], list[OpenIssue]]:
    human = [
        issue(1, "Human: token", "- [ ] a\n- [ ] b", ("needs-human",), day=10),  # 10 min, 2 unlocks
        issue(2, "Human: decide dark mode", "yes/no", ("needs-human",), day=12),  # 5 min, 1 unlock
        issue(3, "Human: dead end", "- [ ] a", ("needs-human",), day=1),  # nothing unlocked
        issue(4, "Human: parked", "x", ("needs-human", "parked"), day=1),
        issue(5, "Human: decide too", "yes/no", ("needs-human",), day=12),  # 5 min, 1 unlock
        issue(6, "Human: old", "- [ ] a", ("needs-human",), day=2),  # 5 min, 1 unlock
    ]
    others = [
        issue(20, "A", "Depends on #1"),
        issue(21, "B", "Depends on #1"),
        issue(22, "C", "Depends on #2"),
        issue(23, "D", "Depends on #5"),
        issue(24, "E", "Depends on #6"),
    ]
    return human, human + others


def test_rank_is_value_per_minute_then_decision_then_age() -> None:
    human, all_open = _fixture()
    items = build_items(human, all_open, NOW)
    assert 4 not in {i.number for i in items}  # parked
    order = [i.number for i in rank(items, limit=10)]
    # #2 #5 #6 and #1 all unlock 1 per 5 min; decisions first, then older, then number
    assert order == [2, 5, 6, 1, 3]
    assert [i.number for i in rank(items)] == [2, 5, 6]


def test_item_that_unlocks_nothing_ranks_last_and_age_is_in_days() -> None:
    human, all_open = _fixture()
    items = {i.number: i for i in build_items(human, all_open, NOW)}
    assert items[3].unlocks == ()
    assert items[3].age_days == 14
    assert items[1].minutes == 10 and items[1].kind == "task"
    assert items[2].kind == "decision"


def test_rank_limit_zero_and_empty() -> None:
    assert rank([], 3) == []
    human, all_open = _fixture()
    assert rank(build_items(human, all_open, NOW), 0) == []


def _item(n: int, minutes: int, unlocks: tuple[str, ...]) -> UnblockItem:
    return UnblockItem(n, f"t{n}", 1, minutes, "task", unlocks)


def test_total_line_for_none_one_and_three() -> None:
    assert total_line([]) == "Nothing is waiting on you."
    assert total_line([_item(1, 5, ("X",))]) == "1 thing, about 5 minutes, would switch on X"
    three = [_item(1, 10, ("X",)), _item(2, 5, ("Y", "X")), _item(3, 10, ("Z",))]
    assert total_line(three) == "3 things, about 25 minutes, would switch on X, Y and Z"
    assert total_line([_item(1, 5, ())]) == "1 thing, about 5 minutes"
    many = [_item(1, 5, ("A", "B", "C", "D", "E"))]
    assert total_line(many).endswith("would switch on A, B, C and 2 more")


# ---- tinker hour ----

from datetime import timedelta  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

from homeserver.unblock import pick_gap, tinker_gaps  # noqa: E402

TZ = ZoneInfo("Europe/Copenhagen")
WED_NOON = datetime(2026, 12, 16, 12, 0, tzinfo=TZ)


def local(day: int, h: int, m: int = 0) -> datetime:
    return datetime(2026, 12, day, h, m, tzinfo=TZ)


def _top(minutes: int = 10) -> list[UnblockItem]:
    return [UnblockItem(1, "t", 3, minutes, "task", ("X",))]


def test_pick_gap_prefers_the_first_free_evening() -> None:
    gaps = tinker_gaps([], WED_NOON, TZ)
    block = pick_gap(_top(), gaps, TZ)
    assert block is not None
    assert (block.start, block.end) == (local(16, 19), local(16, 19, 20))
    assert block.numbers == (1,)


def test_busy_evening_moves_to_the_free_part_or_next_day() -> None:
    busy = [(local(16, 18), local(16, 20, 55))]
    block = pick_gap(_top(), tinker_gaps(busy, WED_NOON, TZ), TZ)
    assert block is not None and block.start == local(17, 19)


def test_length_is_clamped_to_20_to_30() -> None:
    block = pick_gap(_top(60), tinker_gaps([], WED_NOON, TZ), TZ)
    assert block is not None and block.end - block.start == timedelta(minutes=30)


def test_falls_back_to_daytime_when_all_evenings_are_busy() -> None:
    busy = [(local(d, 18), local(d, 22)) for d in range(16, 23)]
    block = pick_gap(_top(), tinker_gaps(busy, WED_NOON, TZ), TZ)
    assert block is not None and block.start == local(16, 13)


def test_no_gap_gives_no_block() -> None:
    busy = [(local(d, 0), local(d + 1, 0)) for d in range(16, 24)]
    assert pick_gap(_top(), tinker_gaps(busy, WED_NOON, TZ), TZ) is None
    assert pick_gap([], [(local(16, 19), local(16, 21))], TZ) is None


def test_never_inside_quiet_hours() -> None:
    late = [(local(16, 21, 45), local(16, 23, 30))]
    assert pick_gap(_top(), late, TZ) is None  # 21:45 + 20 min ends inside quiet hours
    assert pick_gap(_top(), [(local(16, 5), local(16, 8))], TZ) is not None  # 07:00 onwards
    block = pick_gap(_top(), [(local(16, 5), local(16, 8))], TZ)
    assert block is not None and block.start == local(16, 7)
