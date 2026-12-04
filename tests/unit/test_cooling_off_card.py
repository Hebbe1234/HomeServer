from datetime import UTC, datetime

from homeserver.cooling_off_card import build_card, find_duplicates
from homeserver.queries import BudgetCategory, BudgetGroup, BudgetSummary


def cat(name: str, remaining: float) -> BudgetCategory:
    return BudgetCategory(name, 0.0, 0.0, remaining, remaining < 0)


def summary(groups: list[BudgetGroup], stale: bool = False) -> BudgetSummary:
    return BudgetSummary(
        currency="DKK",
        month="2026-12",
        day_of_month=4,
        days_in_month=31,
        month_share=0.1,
        budgeted=0.0,
        spent=0.0,
        spent_share=None,
        groups=groups,
        accounts=[],
        scheduled=[],
        as_of=datetime(2026, 12, 4, tzinfo=UTC),
        stale=stale,
    )


def group(name: str, cats: list[BudgetCategory]) -> BudgetGroup:
    return BudgetGroup(name, 0.0, 0.0, sum(c.remaining for c in cats), cats)


BUDGET = summary([group("Fun", [cat("Fun money", 800.0)]), group("Bills", [cat("Rent", 500.0)])])


def test_over_by_when_price_exceeds_category_balance() -> None:
    card = build_card(1099, BUDGET, "fun money", [])
    c = card["budget"]["category"]
    assert c == {
        "available": True,
        "name": "Fun money",
        "balance": 800.0,
        "after_price": -299.0,
        "over_by": 299.0,
    }
    assert card["budget"]["left_to_spend"] == {
        "available": True,
        "now": 1300.0,
        "after_price": 201.0,
    }
    assert "Fun money: 800 kr left, over by 299 kr" in card["lines"]


def test_affordable_shows_balance_after_paying() -> None:
    card = build_card(300, BUDGET, "Fun money", [])
    assert card["budget"]["category"]["over_by"] == 0.0
    assert card["lines"][0] == "Fun money: 800 kr left, 500 kr after paying 300 kr"


def test_partial_category_name_matches() -> None:
    b = summary([group("Fun", [cat("Fun money (Rasmus)", 50.0)])])
    assert build_card(10, b, "Fun money", [])["budget"]["category"]["available"] is True


def test_no_category_match_omits_category_but_keeps_left_to_spend() -> None:
    card = build_card(100, BUDGET, "Hobbies", [])
    assert card["budget"]["category"] == {"available": False}
    assert card["budget"]["left_to_spend"]["available"] is True
    assert not any("Hobbies" in line for line in card["lines"])


def test_blank_category_setting_is_no_match() -> None:
    assert build_card(100, BUDGET, "  ", [])["budget"]["category"] == {"available": False}


def test_no_ynab_data_sets_flags_and_no_lines() -> None:
    card = build_card(100, summary([]), "Fun money", [])
    assert card["budget"]["available"] is False
    assert card["budget"]["category"] == {"available": False}
    assert card["budget"]["left_to_spend"] == {"available": False}
    assert card["lines"] == []


def test_duplicates_from_each_source_and_ignoring_people() -> None:
    results = {
        "library": [{"ref": "b1", "title": "The Kindle Book"}],
        "birthdays": [
            {"ref": "person:3", "title": "Kindle Karen"},
            {"ref": "gift:9", "title": "Kindle for Mom"},
        ],
    }
    seen: list[tuple[str, str]] = []

    def fake(source: str, q: str) -> list[dict[str, str]]:
        seen.append((source, q))
        return results.get(source, [])

    hits = find_duplicates("Kindle", fake)
    assert [(h["source"], h["title"]) for h in hits] == [
        ("library", "The Kindle Book"),
        ("gift ideas", "Kindle for Mom"),
    ]
    assert {s for s, _ in seen} == {"library", "letterboxd", "storygraph", "birthdays"}
    card = build_card(10, BUDGET, "Fun money", hits)
    assert "Already in your library: The Kindle Book" in card["lines"]


def test_no_duplicates_when_nothing_matches() -> None:
    assert find_duplicates("Kindle", lambda s, q: []) == []
