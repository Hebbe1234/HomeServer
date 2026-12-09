from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from homeserver.papercut_clusters import (
    CUT_WINDOW_DAYS,
    Cut,
    cluster_key,
    due_clusters,
    review_line,
)

UTC_TZ = ZoneInfo("UTC")
NOW = datetime(2026, 12, 9, 12, tzinfo=UTC)


def cut(
    i: int,
    day: tuple[int, int, int],
    screen: str | None = "day",
    card: str | None = "weather",
    text: str | None = None,
) -> Cut:
    return Cut(i, datetime(*day, 10, tzinfo=UTC), screen, card, text)


def test_key_uses_screen_and_card_then_a_text_keyword() -> None:
    assert cluster_key(cut(1, (2026, 12, 1))) == "day/weather"
    assert cluster_key(cut(1, (2026, 12, 1), card=None)) == "day"
    assert cluster_key(cut(1, (2026, 12, 1), None, None, "The clock is too small")) == "kw:clock"
    assert cluster_key(cut(1, (2026, 12, 1), None, None, None)) == "unknown"


def test_three_distinct_weeks_files_and_two_weeks_does_not() -> None:
    w1, w3, w4 = (2026, 11, 16), (2026, 11, 30), (2026, 12, 7)
    three = [cut(1, w1), cut(2, w3), cut(3, w4)]
    assert [c.key for c in due_clusters(three, NOW, UTC_TZ, set())] == ["day/weather"]
    assert due_clusters(three[:2], NOW, UTC_TZ, set()) == []


def test_many_cuts_in_one_week_count_once() -> None:
    cuts = [cut(i, (2026, 12, 7 + i % 2)) for i in range(6)] + [cut(9, (2026, 11, 30))]
    assert due_clusters(cuts, NOW, UTC_TZ, set()) == []


def test_filed_clusters_are_not_returned_again() -> None:
    cuts = [cut(1, (2026, 11, 16)), cut(2, (2026, 11, 30)), cut(3, (2026, 12, 7))]
    assert due_clusters(cuts, NOW, UTC_TZ, {"day/weather"}) == []


def test_week_boundary_sunday_and_monday_are_different_weeks() -> None:
    # Sun 6 Dec and Mon 7 Dec are different ISO weeks; Sun 29 Nov is a third.
    cuts = [cut(1, (2026, 11, 29)), cut(2, (2026, 12, 6)), cut(3, (2026, 12, 7))]
    assert len(due_clusters(cuts, NOW, UTC_TZ, set())) == 1
    same = [cut(1, (2026, 12, 7)), cut(2, (2026, 12, 8)), cut(3, (2026, 12, 13))]
    assert due_clusters(same, datetime(2026, 12, 14, tzinfo=UTC), UTC_TZ, set()) == []


def test_week_boundary_uses_local_time() -> None:
    cph = ZoneInfo("Europe/Copenhagen")
    # 23:30 UTC Sunday is Monday 00:30 in Copenhagen: a different week there.
    late = Cut(1, datetime(2026, 12, 6, 23, 30, tzinfo=UTC), "day", "weather", None)
    cuts = [cut(2, (2026, 11, 29)), cut(3, (2026, 12, 2)), late]
    assert len(due_clusters(cuts, NOW, cph, set())) == 1
    assert due_clusters(cuts, NOW, UTC_TZ, set()) == []


def test_year_wrap_counts_iso_weeks_across_new_year() -> None:
    now = datetime(2027, 1, 12, tzinfo=UTC)
    # 2026-12-28 is week 53 of 2026; 2027-01-04 is week 1; 2027-01-11 is week 2.
    cuts = [cut(1, (2026, 12, 28)), cut(2, (2027, 1, 4)), cut(3, (2027, 1, 11))]
    assert len(due_clusters(cuts, now, UTC_TZ, set())) == 1
    # 2025-12-29 and 2026-01-01 are both ISO week 1 of 2026: one week.
    same = [cut(1, (2025, 12, 29)), cut(2, (2026, 1, 1)), cut(3, (2026, 1, 8))]
    assert due_clusters(same, datetime(2026, 1, 12, tzinfo=UTC), UTC_TZ, set()) == []


def test_cuts_older_than_the_window_age_out() -> None:
    assert CUT_WINDOW_DAYS == 60
    old = cut(1, (2026, 10, 5))  # 65 days before NOW
    cuts = [old, cut(2, (2026, 11, 30)), cut(3, (2026, 12, 7))]
    assert due_clusters(cuts, NOW, UTC_TZ, set()) == []


def test_review_line_counts_week_and_recurring_clusters() -> None:
    cuts = [
        cut(1, (2026, 11, 20)),
        cut(2, (2026, 12, 1)),  # week of 30 Nov: day/weather again
        cut(3, (2026, 12, 2), "plan", "tasks"),
        cut(4, (2026, 12, 3), "plan", "tasks"),  # same week twice: not recurring
        cut(5, (2026, 12, 4), "x", "y"),  # one-off
    ]
    line = review_line(cuts, date(2026, 11, 30), UTC_TZ)
    assert line == "4 papercuts, 1 recurring"


def test_review_line_none_without_papercuts_that_week() -> None:
    assert review_line([cut(1, (2026, 11, 20))], date(2026, 11, 30), UTC_TZ) is None
    one = [cut(1, (2026, 12, 1))]
    assert review_line(one, date(2026, 11, 30), UTC_TZ) == "1 papercut, 0 recurring"
