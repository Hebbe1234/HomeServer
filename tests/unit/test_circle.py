from datetime import date, timedelta

from homeserver.circle import Person, person_occurrences, person_stats

D = date(2026, 12, 9)
PEOPLE = [Person("Mette"), Person("Mads", ("Madsen",)), Person("Ann"), Person("Lars"), Person("Bo")]


def occ(*titles: str) -> dict[str, list[date]]:
    return person_occurrences([(t, D) for t in titles], PEOPLE)


def who(title: str) -> set[str]:
    return {n for n, d in occ(title).items() if d}


def test_danish_and_english_titles() -> None:
    assert who("Frokost med Mads") == {"Mads"}
    assert who("Dinner with Mette") == {"Mette"}
    assert who("Mette og Lars hos os") == {"Mette", "Lars"}


def test_whole_word_only() -> None:
    assert who("Metteville") == set()
    assert who("Annual review") == set()


def test_case_insensitive_and_alias() -> None:
    assert who("kaffe med mette") == {"Mette"}
    assert who("Aftensmad hos MADSEN") == {"Mads"}


def test_common_word_needs_capital_or_alias() -> None:
    assert who("bo i sommerhus") == set()
    assert who("Frokost med Bo") == {"Bo"}
    people = [Person("Bo", ("bobo",))]
    assert person_occurrences([("hej bobo", D)], people)["Bo"] == [D]


def test_distinct_days() -> None:
    r = person_occurrences([("Mette kaffe", D), ("Mette frokost", D)], PEOPLE)
    assert r["Mette"] == [D]


def _every(weeks: int, n: int, end: date) -> list[date]:
    return [end - timedelta(weeks=weeks * i) for i in range(n)]


def test_weekly_excluded() -> None:
    assert person_stats(_every(1, 6, D), D) is None


def test_fewer_than_three_excluded() -> None:
    assert person_stats(_every(5, 2, D), D) is None


def test_every_five_weeks_unseen_nine() -> None:
    last = D - timedelta(weeks=9)
    s = person_stats(_every(5, 4, last), D)
    assert s is not None
    assert s.last_seen == last and s.median_gap == 35 and s.count == 4
    assert s.ratio == 1.8


def test_target_gap_override() -> None:
    days = _every(1, 5, D - timedelta(days=28))
    assert person_stats(days, D) is None
    s = person_stats(days, D, target_gap_days=14)
    assert s is not None and s.ratio == 2.0


# --- review rows, slot phrasing, line ---

from datetime import datetime  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

from homeserver.circle import (  # noqa: E402
    CircleEntry,
    circle_line,
    review_rows,
    slot_label,
    weeks_label,
)
from homeserver.event_picker import Slot  # noqa: E402

TZ = ZoneInfo("Europe/Copenhagen")


def slot(y: int, m: int, d: int, h1: int, h2: int) -> Slot:
    return Slot(datetime(y, m, d, h1, tzinfo=TZ), datetime(y, m, d, h2, tzinfo=TZ))


def entry(name: str, last_days_ago: int, gap: float, ratio: float) -> CircleEntry:
    return CircleEntry(name, D - timedelta(days=last_days_ago), gap, ratio, 4, None, None, None)


def test_slot_label_names_the_day_and_part() -> None:
    assert slot_label(slot(2026, 12, 10, 18, 22)) == "Thursday evening"
    assert slot_label(slot(2026, 12, 12, 12, 18)) == "Saturday lunch"
    assert slot_label(slot(2026, 12, 13, 15, 18)) == "Sunday afternoon"


def test_weeks_label_rounds_and_never_says_zero() -> None:
    assert [weeks_label(d) for d in (63, 35, 3)] == [9, 5, 1]


def test_line_with_two_slots() -> None:
    line = circle_line(entry("Mette", 63, 35, 1.8), ["Thursday evening", "Saturday lunch"], D)
    assert line == (
        "Mette: 9 weeks, you usually meet every 5. You are free Thursday evening and Saturday lunch"
    )


def test_line_with_one_or_no_slot() -> None:
    e = entry("Mette", 63, 35, 1.8)
    assert circle_line(e, ["Thursday evening"], D).endswith("You are free Thursday evening")
    assert circle_line(e, [], D) == "Mette: 9 weeks, you usually meet every 5"


def test_review_rows_top_three_with_distinct_slots() -> None:
    entries = [entry(n, 60, 30, 2.0 - i / 10) for i, n in enumerate(["A", "B", "C", "D"])]
    slots = [
        slot(2026, 12, 10, 18, 22),
        slot(2026, 12, 11, 18, 22),
        slot(2026, 12, 12, 12, 18),
        slot(2026, 12, 14, 18, 22),
        slot(2026, 12, 15, 18, 22),
    ]
    rows = review_rows(entries, slots, D)
    assert [r.name for r in rows] == ["A", "B", "C"]
    labels = [s for r in rows for s in r.free_slots]
    assert len(labels) == len(set(labels)) == 5
    assert all(len(r.free_slots) <= 2 for r in rows)
    assert rows[0].free_slots == ["Thursday evening", "Friday evening"]
    assert rows[0].line.startswith("A: 9 weeks, you usually meet every 4. You are free ")


def test_review_rows_without_slots_or_people() -> None:
    assert review_rows([], [slot(2026, 12, 10, 18, 22)], D) == []
    [row] = review_rows([entry("A", 60, 30, 2.0)], [], D)
    assert row.free_slots == [] and row.line == "A: 9 weeks, you usually meet every 4"
