from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from homeserver.almanac import (
    DEFAULT_PATH,
    AlmanacError,
    Entry,
    due_entries,
    load_almanac,
    next_occurrence,
    parse_almanac,
)


def _entry(rule: dict[str, int], overrides: dict[int, date] | None = None) -> Entry:
    return Entry(
        id="x",
        title="X",
        url="https://example.org",
        verified_on=date(2026, 1, 1),
        rule=rule,
        overrides=overrides or {},
        approx=False,
    )


def test_fixed_date_this_year_and_today_counts() -> None:
    e = _entry({"month": 5, "day": 1})
    assert next_occurrence(e, date(2026, 4, 1)) == date(2026, 5, 1)
    assert next_occurrence(e, date(2026, 5, 1)) == date(2026, 5, 1)


def test_year_wrap_to_next_january() -> None:
    e = _entry({"month": 1, "day": 10})
    assert next_occurrence(e, date(2026, 12, 31)) == date(2027, 1, 10)


def test_override_replaces_default_for_that_year_only() -> None:
    e = _entry({"month": 5, "day": 1}, {2026: date(2026, 5, 20)})
    assert next_occurrence(e, date(2026, 4, 1)) == date(2026, 5, 20)
    assert next_occurrence(e, date(2026, 5, 2)) == date(2026, 5, 20)
    assert next_occurrence(e, date(2026, 5, 21)) == date(2027, 5, 1)


def test_override_moving_date_before_today_falls_to_next_year() -> None:
    e = _entry({"month": 5, "day": 1}, {2026: date(2026, 4, 1)})
    assert next_occurrence(e, date(2026, 4, 15)) == date(2027, 5, 1)


def test_leap_day_falls_on_28_feb_in_common_years() -> None:
    e = _entry({"month": 2, "day": 29})
    assert next_occurrence(e, date(2027, 1, 1)) == date(2027, 2, 28)
    assert next_occurrence(e, date(2028, 1, 1)) == date(2028, 2, 29)
    assert next_occurrence(e, date(2028, 3, 1)) == date(2029, 2, 28)


def test_nth_weekday_rule() -> None:
    e = _entry({"month": 3, "nth": 2, "weekday": 0})  # second Monday of March
    assert next_occurrence(e, date(2026, 1, 1)) == date(2026, 3, 9)
    last = _entry({"month": 3, "nth": -1, "weekday": 4})  # last Friday
    assert next_occurrence(last, date(2026, 1, 1)) == date(2026, 3, 27)


def test_fifth_weekday_skips_months_that_lack_it() -> None:
    e = _entry({"month": 2, "nth": 5, "weekday": 0})  # a fifth Monday in February
    assert next_occurrence(e, date(2026, 1, 1)) == date(2044, 2, 29)


def test_due_entries_horizon_sorted() -> None:
    a = _entry({"month": 1, "day": 5})
    b = replace(a, id="b", rule={"month": 1, "day": 2})
    due = due_entries([a, b], date(2026, 12, 31), 10)
    assert [(e.id, d) for e, d in due] == [("b", date(2027, 1, 2)), ("x", date(2027, 1, 5))]
    assert due_entries([a, b], date(2026, 12, 31), 1) == []


_OK = "id: a, title: t, url: https://x, verified_on: 2026-01-01"


@pytest.mark.parametrize(
    "text",
    [
        "entries: [",
        "entries: {a: 1}",
        "foo: 1",
        "entries: [{id: a}]",
        f"entries: [{{{_OK}, rule: {{month: 13, day: 1}}}}]",
        f"entries: [{{{_OK}, rule: {{month: 2, day: 30}}}}]",
        f"entries: [{{{_OK}, rule: {{month: 1}}}}]",
        "entries: [{id: a, title: t, url: https://x, verified_on: nope, rule: {month: 1, day: 1}}]",
        f"entries: [{{{_OK}, rule: {{month: 1, day: 1}}, overrides: {{2026: 2027-01-01}}}}]",
    ],
)
def test_invalid_yaml_rejected(text: str) -> None:
    with pytest.raises(AlmanacError):
        parse_almanac(text)


def test_duplicate_ids_rejected() -> None:
    one = f"{{{_OK}, rule: {{month: 1, day: 1}}}}"
    with pytest.raises(AlmanacError):
        parse_almanac(f"entries: [{one}, {one}]")


def test_shipped_file_schema() -> None:
    assert Path(DEFAULT_PATH).is_file()
    entries = load_almanac()
    assert len(entries) == 10
    assert len({e.id for e in entries}) == 10
    for e in entries:
        assert e.url.startswith("https://")
        assert next_occurrence(e, date(2026, 12, 11)) >= date(2026, 12, 11)
    by_id = {e.id: e for e in entries}
    assert next_occurrence(by_id["correction-deadline"], date(2026, 4, 1)) == date(2026, 5, 20)
    assert next_occurrence(by_id["correction-deadline"], date(2027, 4, 1)) == date(2027, 5, 1)


def test_visible_entries_skips_dismissed_year_and_returns_next() -> None:
    from homeserver.almanac import Dismissal, visible_entries

    e = Entry("k", "K", "https://x.dk", date(2026, 1, 1), {"month": 12, "day": 31}, {}, False)
    today = date(2026, 12, 11)
    gone = [Dismissal("k", 2026, True, None)]
    assert visible_entries([e], today, 60, gone) == []
    assert visible_entries([e], today, 400, gone) == [(e, date(2027, 12, 31))]


def test_snooze_hides_until_its_date() -> None:
    from homeserver.almanac import Dismissal, visible_entries

    e = Entry("k", "K", "https://x.dk", date(2026, 1, 1), {"month": 12, "day": 31}, {}, False)
    snooze = [Dismissal("k", 2026, False, date(2026, 12, 20))]
    assert visible_entries([e], date(2026, 12, 19), 60, snooze) == []
    assert visible_entries([e], date(2026, 12, 20), 60, snooze) == [(e, date(2026, 12, 31))]


def test_review_lines_cover_the_next_30_days_and_skip_dismissed() -> None:
    from homeserver.almanac import Dismissal, review_lines

    a = replace(_entry({"month": 12, "day": 31}), id="a", title="Adjust forskud")
    b = replace(_entry({"month": 1, "day": 20}), id="b", title="Far away")
    c = replace(_entry({"month": 12, "day": 20}), id="c", title="Hidden one")
    today = date(2026, 12, 11)
    lines = review_lines([b, a, c], today, [Dismissal("c", 2026, True, None)])
    assert lines == ["31 Dec (in 20 days): Adjust forskud"]


def test_review_lines_say_today_and_mark_approximate_dates() -> None:
    from homeserver.almanac import review_lines

    e = replace(_entry({"month": 12, "day": 11}), title="Opens", approx=True)
    assert review_lines([e], date(2026, 12, 11), []) == ["11 Dec (today, approx): Opens"]
