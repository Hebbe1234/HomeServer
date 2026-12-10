from dataclasses import dataclass
from datetime import date
from zoneinfo import ZoneInfo

from homeserver.price_tags import PriceTag, Spend, parse_categories, price_tag, spend_rows

TZ = ZoneInfo("Europe/Copenhagen")
TODAY = date(2026, 12, 10)
CATS = parse_categories("Eating out, Fun")


@dataclass(frozen=True)
class Ev:
    id: str
    summary: str
    start: str
    end: str
    all_day: bool = False


def dinner(id: str, day: str, title: str = "Dinner out") -> Ev:
    return Ev(id, title, f"{day}T18:00:00+01:00", f"{day}T21:00:00+01:00")


def spend(day: str, amount: float, cat: str = "Eating out") -> Spend:
    return Spend(date.fromisoformat(day), amount, cat)


HISTORY = [
    dinner("a", "2026-09-05"),
    dinner("b", "2026-10-03", "dinner  out!"),
    dinner("c", "2026-11-07"),
]
SPEND = [
    spend("2026-09-05", -200.0),
    spend("2026-09-06", -10.0),
    spend("2026-10-03", -300.0),
    spend("2026-11-08", -480.0),
]


def tag(history=HISTORY, transactions=SPEND, title="Dinner out", **kw) -> PriceTag | None:  # type: ignore[no-untyped-def]
    return price_tag(title, history, transactions, CATS, TODAY, tz=TZ, **kw)


def test_parse_categories_is_case_insensitive_and_trimmed() -> None:
    assert parse_categories(" Eating out, FUN ,,") == frozenset({"eating out", "fun"})


def test_three_occurrences_give_median_range_and_sample_size() -> None:
    assert tag() == PriceTag(median=300.0, low=210.0, high=480.0, samples=3)


def test_no_matching_events_gives_none() -> None:
    assert tag(title="Dentist") is None


def test_two_samples_is_not_enough() -> None:
    assert tag(history=HISTORY[:2]) is None


def test_other_categories_and_deleted_rows_are_ignored() -> None:
    rows = [*SPEND, spend("2026-09-05", -999.0, "Rent")]
    assert tag(transactions=rows) == PriceTag(300.0, 210.0, 480.0, 3)
    only_deleted = spend_rows(
        [{"date": "2026-09-05", "amount": -500.0, "category_name": "Fun", "deleted": True}]
    )
    assert only_deleted == []


def test_occurrences_without_spend_do_not_count_as_samples() -> None:
    assert tag(transactions=SPEND[:3]) is None


def test_the_event_itself_and_future_events_are_never_counted() -> None:
    future = [*HISTORY, dinner("f", "2026-12-20")]
    rows = [*SPEND, spend("2026-12-20", -5000.0)]
    assert tag(history=future, transactions=rows) == PriceTag(300.0, 210.0, 480.0, 3)
    itself = [*HISTORY, dinner("me", "2026-11-20")]
    rows = [*SPEND, spend("2026-11-20", -5000.0)]
    assert tag(history=itself, transactions=rows, event_id="me") == PriceTag(300.0, 210.0, 480.0, 3)


def test_all_day_events_use_their_date() -> None:
    hist = [
        Ev(str(i), "Concert", f"{d}", f"{d}", True)
        for i, d in enumerate(["2026-09-05", "2026-10-03", "2026-11-07"])
    ]
    result = tag(history=hist, title="Concert")
    assert result == PriceTag(300.0, 210.0, 480.0, 3)


def test_duplicate_history_rows_count_once() -> None:
    assert tag(history=[*HISTORY, HISTORY[0]]) == PriceTag(300.0, 210.0, 480.0, 3)


def test_split_rows_count_their_own_categories() -> None:
    rows = spend_rows(
        [
            {
                "date": "2026-09-05",
                "amount": -500.0,
                "category_name": "Split",
                "deleted": False,
                "splits": [
                    {"amount": -200.0, "category_name": "Eating out"},
                    {"amount": -300.0, "category_name": "Rent"},
                ],
            },
            {"date": "2026-09-06", "amount": -10.0, "category_name": "Fun", "splits": []},
        ]
    )
    assert rows == [
        spend("2026-09-05", -200.0),
        spend("2026-09-05", -300.0, "Rent"),
        spend("2026-09-06", -10.0, "Fun"),
    ]
