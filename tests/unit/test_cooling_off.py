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
