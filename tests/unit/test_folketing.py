from datetime import date, datetime

import pytest

from homeserver.folketing import category_topics, changed, match, parse_topics
from homeserver.sources.folketing.client import Bill


def bill(title: str = "Lov om elafgift", summary: str = "", **over: object) -> Bill:
    fields: dict[str, object] = {
        "id": 1,
        "number": "L 1",
        "title": title,
        "summary": summary,
        "status_id": 11,
        "status": "Anmeldt",
        "vote_conclusion": "",
        "next_vote": None,
        "updated": datetime(2026, 12, 18),
    }
    return Bill(**{**fields, **over})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("title", "summary", "topics", "expected"),
    [
        ("Lov om ELAFGIFT", "", ["elafgift", "bil"], ["elafgift"]),
        (
            "Lov om skat",
            "Sænker registreringsafgift for bil.",
            ["bil", "registreringsafgift"],
            ["bil", "registreringsafgift"],
        ),
        ("Lov om fiskeri", "Torsk.", ["elafgift", "bibliotek"], []),
        ("Aalborg Universitet", "", ["aalborg"], ["aalborg"]),
        ("Lov om skat", "", ["", "  "], []),
        ("Lov om skat", "", [], []),
    ],
)
def test_match(title: str, summary: str, topics: list[str], expected: list[str]) -> None:
    assert match(bill(title, summary), topics) == expected


def test_changed_table() -> None:
    stored = {"status_id": 11, "next_vote": "2026-12-22"}
    same = bill(next_vote=date(2026, 12, 22))
    assert not changed(stored, same)
    assert changed(None, same)
    assert changed(stored, bill(next_vote=date(2026, 12, 22), status_id=12))
    assert changed(stored, bill(next_vote=date(2027, 1, 5)))
    assert changed(stored, bill(next_vote=None))
    assert not changed({"status_id": 11, "next_vote": None}, bill())


def test_parse_topics_trims_and_dedupes() -> None:
    assert parse_topics(" elafgift, Bil ,,bil,Aalborg ") == ["elafgift", "Bil", "Aalborg"]
    assert parse_topics("") == []


def test_category_topics_drops_short_names() -> None:
    assert category_topics(["Mad", " Groceries ", "Bil", "Energi"]) == ["Groceries", "Energi"]
