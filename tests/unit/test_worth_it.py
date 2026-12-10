from datetime import UTC, date, datetime

import pytest

from homeserver.worth_it import (
    Purchase,
    category_tallies,
    mirror_lines,
    next_worth_it_card,
    parse_purchases,
    validate_verdict,
)

TODAY = date(2026, 12, 10)  # a Thursday, ISO week 50
CATS = frozenset({"shopping", "electronics", "hobbies"})


def buy(
    id: str, day: str, amount: float = -899.0, category: str | None = "Electronics"
) -> Purchase:
    return Purchase(id, date.fromisoformat(day), amount, category)


def card(
    purchases: list[Purchase], answered: dict[str, datetime] | None = None, min_amount: int = 300
) -> str | None:
    result = next_worth_it_card(
        purchases, answered or {}, TODAY, min_amount=min_amount, categories=CATS, delay_days=21
    )
    return result.transaction_id if result else None


def test_old_enough_expensive_purchase_yields_a_card() -> None:
    result = next_worth_it_card(
        [buy("a", "2026-11-18")], {}, TODAY, min_amount=300, categories=CATS, delay_days=21
    )
    assert result is not None
    assert (result.transaction_id, result.amount, result.category, result.days_ago) == (
        "a",
        899.0,
        "Electronics",
        22,
    )
    assert result.day == date(2026, 11, 18)


def test_age_boundary_is_inclusive() -> None:
    assert card([buy("a", "2026-11-19")]) == "a"  # exactly 21 days
    assert card([buy("a", "2026-11-20")]) is None  # 20 days
    assert card([buy("a", "2026-11-30")]) is None  # 10 days


def test_amount_threshold_is_inclusive_and_inflows_never_count() -> None:
    assert card([buy("a", "2026-11-01", -300.0)]) == "a"
    assert card([buy("a", "2026-11-01", -299.99)]) is None
    assert card([buy("a", "2026-11-01", 5000.0)]) is None


def test_category_must_be_included_case_insensitively() -> None:
    assert card([buy("a", "2026-11-01", category="SHOPPING")]) == "a"
    assert card([buy("a", "2026-11-01", category="Groceries")]) is None
    assert card([buy("a", "2026-11-01", category=None)]) is None


def test_answered_purchases_are_skipped() -> None:
    old = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)  # earlier ISO week
    assert card([buy("a", "2026-11-01"), buy("b", "2026-11-05")], {"a": old}) == "b"


def test_oldest_first() -> None:
    assert card([buy("new", "2026-11-10"), buy("old", "2026-10-01")]) == "old"


def test_one_card_per_iso_week() -> None:
    this_week = datetime(2026, 12, 7, 8, 0, tzinfo=UTC)  # Monday of the current ISO week
    assert card([buy("a", "2026-11-01"), buy("b", "2026-11-05")], {"a": this_week}) is None
    last_week = datetime(2026, 12, 6, 23, 0, tzinfo=UTC)  # Sunday, the week before
    assert card([buy("a", "2026-11-01"), buy("b", "2026-11-05")], {"a": last_week}) == "b"


def test_split_parts_are_grouped_per_category() -> None:
    rows = parse_purchases(
        [
            {
                "id": "s",
                "date": "2026-11-01",
                "amount": -900.0,
                "category_name": None,
                "splits": [
                    {"amount": -250.0, "category_name": "Electronics"},
                    {"amount": -150.0, "category_name": "Electronics"},
                    {"amount": -100.0, "category_name": "Hobbies"},
                    {"amount": -400.0, "category_name": "Groceries"},
                ],
            }
        ]
    )
    result = next_worth_it_card(rows, {}, TODAY, min_amount=300, categories=CATS, delay_days=21)
    assert result is not None
    assert (result.transaction_id, result.category, result.amount) == ("s", "Electronics", 400.0)


def test_parse_purchases_drops_deleted_and_broken_rows() -> None:
    rows = parse_purchases(
        [
            {"id": "x", "date": "2026-11-01", "amount": -500.0, "category_name": "Shopping"},
            {"id": "d", "date": "2026-11-01", "amount": -500.0, "deleted": True},
            {"id": "b", "date": "nope", "amount": -500.0, "category_name": "Shopping"},
            {"date": "2026-11-01", "amount": -500.0, "category_name": "Shopping"},
        ]
    )
    assert [r.id for r in rows] == ["x"]


def test_validate_verdict() -> None:
    assert validate_verdict("meh") == "meh"
    with pytest.raises(ValueError):
        validate_verdict("maybe")


def _answers(*rows: tuple[str, str, str]) -> tuple[dict[str, str], list[Purchase]]:
    verdicts = {tid: v for tid, _, v in rows}
    return verdicts, [buy(tid, "2026-10-01", category=c) for tid, c, _ in rows]


def test_mirror_is_silent_under_five_verdicts() -> None:
    verdicts, purchases = _answers(
        ("a", "Electronics", "yes"), ("b", "Electronics", "no"),
        ("c", "Hobbies", "meh"), ("d", "Hobbies", "yes"),
    )  # fmt: skip
    assert mirror_lines(verdicts, purchases) == []


def test_mirror_has_one_line_per_category_most_answered_first() -> None:
    verdicts, purchases = _answers(
        ("a", "Electronics", "yes"), ("b", "Electronics", "no"), ("c", "Electronics", "meh"),
        ("d", "Electronics", "no"), ("e", "Hobbies", "yes"),
    )  # fmt: skip
    assert mirror_lines(verdicts, purchases) == [
        "Electronics: 1 of 4 worth it",
        "Hobbies: 1 of 1 worth it",
    ]


def test_tallies_skip_unknown_or_uncategorised_and_use_the_biggest_split() -> None:
    purchases = [
        Purchase("s", date(2026, 10, 1), -100.0, "Shopping"),
        Purchase("s", date(2026, 10, 1), -900.0, "Electronics"),
        Purchase("n", date(2026, 10, 1), -500.0, None),
    ]
    tallies = category_tallies({"s": "yes", "n": "no", "gone": "meh"}, purchases)
    assert [(t.category, t.yes, t.meh, t.no) for t in tallies] == [("Electronics", 1, 0, 0)]
