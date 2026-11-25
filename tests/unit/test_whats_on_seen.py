from homeserver.sources.whats_on.seen import SeenFilms, normalize_title


def test_normalize_title_case_diacritics_punctuation_and_version_words() -> None:
    assert normalize_title("  AMÉLIE ") == "amelie"
    assert normalize_title("Amelie (3D)") == "amelie"
    assert normalize_title("Rødhætte: Den Sande Historie") == "rodhaette den sande historie"
    assert normalize_title("Frost - dansk tale") == "frost"


def test_match_ignores_case_and_diacritics() -> None:
    seen = SeenFilms([("Amélie", 2001)])
    assert seen.seen("AMELIE", 2001)


def test_year_mismatch_is_unseen() -> None:
    seen = SeenFilms([("Dune", 1984)])
    assert not seen.seen("Dune", 2021)
    assert seen.seen("Dune", 1984)


def test_missing_showing_year_matches_only_when_unambiguous() -> None:
    assert SeenFilms([("Dune", 1984)]).seen("Dune", None)
    assert not SeenFilms([("Dune", 1984), ("Dune", 2021)]).seen("Dune", None)
    assert SeenFilms([("Dune", 1984), ("Dune", 2021)]).seen("Dune", 2021)


def test_diary_without_year_matches_title() -> None:
    assert SeenFilms([("Dune", None)]).seen("Dune", 2021)


def test_unknown_or_empty_is_unseen() -> None:
    assert not SeenFilms([]).seen("Dune", 2021)
    assert not SeenFilms([("Alien", 1979)]).seen("Dune", None)
    assert not SeenFilms([("", None)]).seen("", None)
