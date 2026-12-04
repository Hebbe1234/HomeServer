"""Registry of the fields each source should usually fill, for the quiet failure sentinel.

An extractor names a source's record kind, one field of it, and how to list the units to judge
inside one record's payload (usually the payload itself; for a library snapshot, each loan). A unit
counts as filled when the field is present and not None, an empty string or an empty list; zero
is a real value.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from homeserver.sources.base import Record

Units = Callable[[dict[str, Any]], list[dict[str, Any]]]


def _self(payload: dict[str, Any]) -> list[dict[str, Any]]:
    return [payload]


def _loans(payload: dict[str, Any]) -> list[dict[str, Any]]:
    loans = payload.get("loans")
    return [x for x in loans if isinstance(x, dict)] if isinstance(loans, list) else []


@dataclass(frozen=True)
class Extractor:
    source: str
    kind: str
    field: str  # the name stored in field_fill (and the payload key it reads)
    key: str
    units: Units = _self


def _filled(value: object) -> bool:
    return value is not None and value != "" and value != []


def tally(extractor: Extractor, records: Iterable[Record]) -> tuple[int, int]:
    """(filled, total) of the extractor's field over the units of the given records."""
    filled = total = 0
    for record in records:
        for unit in extractor.units(record.payload):
            total += 1
            filled += _filled(unit.get(extractor.key))
    return filled, total


def _field(
    source: str, kind: str, name: str, key: str | None = None, units: Units = _self
) -> Extractor:
    return Extractor(source, kind, name, key or name, units)


EXTRACTORS: tuple[Extractor, ...] = (
    _field("garmin", "daily_summary", "resting_hr"),
    _field("garmin", "daily_summary", "sleep_seconds"),
    _field("garmin", "daily_summary", "steps"),
    _field("garmin", "activity", "avg_hr"),
    _field("library", "library_snapshot", "loan_author", "author", _loans),
    _field("library", "library_snapshot", "loan_due", "due", _loans),
    _field("ynab", "category", "category_balance", "balance"),
    _field("ynab", "daily_total", "left_to_spend"),
    _field("electricity", "spot_price", "dkk_per_kwh"),
    _field("fuel", "petrol_price", "dkk_per_liter"),
)
