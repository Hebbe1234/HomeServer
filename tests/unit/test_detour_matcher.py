import pytest

from homeserver.sources.detour.matcher import find_place, normalise_payee


@pytest.mark.parametrize(
    ("payee", "expected"),
    [
        ("NETTO 1234 AARHUS", "netto"),
        ("Føtex  Aarhus C", "føtex aarhus c"),
        ("  Bilka 0042 ", "bilka"),
        ("Rema 1000 Skejby", "rema"),
        ("Matas, Nørreport!", "matas nørreport"),
        ("", ""),
    ],
)
def test_normalise_payee(payee: str, expected: str) -> None:
    assert normalise_payee(payee) == expected


def test_finds_known_place_in_task_text() -> None:
    assert find_place("Netto: batterier", {"netto", "bilka"}) == "netto"


def test_ignores_unrelated_tasks_and_partial_words() -> None:
    assert find_place("Ring til tandlægen", {"netto"}) is None
    assert find_place("Book nettomøde", {"netto"}) is None


def test_prefers_the_longest_match() -> None:
    assert find_place("Køb mælk i rema skejby", {"rema", "rema skejby"}) == "rema skejby"
