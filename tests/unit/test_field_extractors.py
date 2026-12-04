from datetime import UTC, datetime

from homeserver.field_extractors import EXTRACTORS, Extractor, tally
from homeserver.sources.base import Record

T = datetime(2026, 12, 3, 12, tzinfo=UTC)


def _ex(source: str, field: str) -> Extractor:
    return next(e for e in EXTRACTORS if e.source == source and e.field == field)


def _rec(source: str, kind: str, payload: dict[str, object]) -> Record:
    return Record(source, kind, "x", payload, T)


def test_garmin_resting_hr_counts_non_null() -> None:
    ex = _ex("garmin", "resting_hr")
    recs = [
        _rec("garmin", ex.kind, {"resting_hr": 52}),
        _rec("garmin", ex.kind, {"resting_hr": None}),
    ]
    assert tally(ex, recs) == (1, 2)


def test_zero_is_filled_but_empty_string_and_list_are_not() -> None:
    ex = _ex("garmin", "steps")
    recs = [_rec("garmin", ex.kind, {"steps": 0}), _rec("garmin", ex.kind, {})]
    assert tally(ex, recs) == (1, 2)


def test_library_counts_each_loan() -> None:
    ex = _ex("library", "loan_author")
    snap = _rec(
        "library",
        ex.kind,
        {"loans": [{"author": "A"}, {"author": ""}, {"author": None}], "reservations": []},
    )
    assert tally(ex, [snap]) == (1, 3)


def test_library_snapshot_without_loans_has_no_rows() -> None:
    ex = _ex("library", "loan_author")
    assert tally(ex, [_rec("library", ex.kind, {"loans": []})]) == (0, 0)


def test_ynab_category_and_daily_total() -> None:
    cat = _ex("ynab", "category_balance")
    assert tally(cat, [_rec("ynab", cat.kind, {"balance": 0.0}), _rec("ynab", cat.kind, {})]) == (
        1,
        2,
    )
    tot = _ex("ynab", "left_to_spend")
    assert tally(tot, [_rec("ynab", tot.kind, {"left_to_spend": 10.5})]) == (1, 1)


def test_prices() -> None:
    el = _ex("electricity", "dkk_per_kwh")
    assert tally(el, [_rec("electricity", el.kind, {"dkk_per_kwh": None})]) == (0, 1)
    fu = _ex("fuel", "dkk_per_liter")
    assert tally(fu, [_rec("fuel", fu.kind, {"dkk_per_liter": 12.3})]) == (1, 1)


def test_registry_has_unique_keys() -> None:
    keys = [(e.source, e.field) for e in EXTRACTORS]
    assert len(keys) == len(set(keys))
    assert {e.source for e in EXTRACTORS} == {"garmin", "library", "ynab", "electricity", "fuel"}
