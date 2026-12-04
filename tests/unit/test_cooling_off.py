from datetime import date

import pytest

from homeserver.cooling_off import decide_on, is_due, validate_item


def test_decide_on_adds_days() -> None:
    assert decide_on(date(2026, 12, 4), 14) == date(2026, 12, 18)
    assert decide_on(date(2026, 12, 25), 14) == date(2027, 1, 8)


def test_is_due_on_and_after_decide_on_only_while_open() -> None:
    d = date(2026, 12, 18)
    assert not is_due(d, None, date(2026, 12, 17))
    assert is_due(d, None, d)
    assert is_due(d, None, date(2026, 12, 30))
    assert not is_due(d, "buy", date(2026, 12, 30))


def test_validate_trims_and_accepts_bounds() -> None:
    assert validate_item("  Kindle ", 0, None) == ("Kindle", 0, None)
    assert validate_item("x" * 120, 1_000_000, " https://a.dk/x ") == (
        "x" * 120,
        1_000_000,
        "https://a.dk/x",
    )
    assert validate_item("a", 5, "  ")[2] is None


@pytest.mark.parametrize(
    ("name", "price", "link"),
    [
        ("", 5, None),
        ("   ", 5, None),
        ("x" * 121, 5, None),
        ("a", -1, None),
        ("a", 1_000_001, None),
        ("a", 5, "javascript:alert(1)"),
        ("a", 5, "ftp://x.dk"),
        ("a", 5, "https://"),
        ("a", 5, "not a url"),
    ],
)
def test_validate_rejects(name: str, price: int, link: str | None) -> None:
    with pytest.raises(ValueError):
        validate_item(name, price, link)


def test_answer_buy_and_drop_set_the_outcome() -> None:
    from homeserver.cooling_off import answer_update

    today = date(2026, 12, 18)
    assert answer_update(None, "buy", today, 14, 0) == {"outcome": "buy"}
    assert answer_update(None, "drop", today, 14, 2) == {"outcome": "drop"}


def test_answer_wait_pushes_the_date_and_counts() -> None:
    from homeserver.cooling_off import answer_update

    assert answer_update(None, "wait", date(2026, 12, 18), 14, 1) == {
        "decide_on": date(2027, 1, 1),
        "snoozed_count": 2,
    }


def test_answering_twice_or_unknown_answer() -> None:
    from homeserver.cooling_off import AlreadyDecided, answer_update

    with pytest.raises(AlreadyDecided):
        answer_update("drop", "buy", date(2026, 12, 18), 14, 0)
    with pytest.raises(ValueError):
        answer_update(None, "maybe", date(2026, 12, 18), 14, 0)


def test_saved_line_hidden_at_zero_and_formats_kroner() -> None:
    from homeserver.cooling_off import saved_line

    assert saved_line(0, 0) is None
    assert saved_line(1099, 2400) == "Saved by waiting: 1.099 kr this week, 2.400 kr in total"
    assert saved_line(0, 2400) == "Saved by waiting: 2.400 kr in total"
