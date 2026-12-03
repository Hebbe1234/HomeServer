"""Tripwires: "tell me when X crosses Y". The closed vocabulary and validation of predicates.

A predicate compares the latest value of one `(source, field)` with a threshold, optionally only
once it has held for `for_hours`. Only the pairs in `FIELDS` exist; anything else is rejected
with a message that lists what is allowed.
"""

from __future__ import annotations

import operator
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import get_fuel, get_library, get_prices, get_whats_on
from homeserver.store.repo import Repository, Tripwire

COMPARATORS: dict[str, Callable[[float, float], bool]] = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "==": operator.eq,
}

Accessor = Callable[[Repository, Settings, Clock], float | None]


def _fuel_price(repo: Repository, settings: Settings, clock: Clock) -> float | None:
    result = get_fuel(repo, settings, clock, 1)
    return None if result is None else result.current.dkk_per_liter


def _electricity_price(repo: Repository, settings: Settings, clock: Clock) -> float | None:
    result = get_prices(repo, settings, clock, None, 1)
    if result is None or result.current is None:
        return None
    return result.current.dkk_per_kwh


def _upcoming_events(repo: Repository, settings: Settings, clock: Clock) -> float | None:
    result = get_whats_on(repo, settings, clock)
    return None if result is None else float(len(result.events))


def _upcoming_films(repo: Repository, settings: Settings, clock: Clock) -> float | None:
    result = get_whats_on(repo, settings, clock, kind="film")
    return None if result is None else float(len(result.events))


def _library_days_to_due(repo: Repository, settings: Settings, clock: Clock) -> float | None:
    result = get_library(repo, settings, clock)
    if result is None or result.next_due is None:
        return None
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    return float((result.next_due - today).days)


def _library_overdue(repo: Repository, settings: Settings, clock: Clock) -> float | None:
    result = get_library(repo, settings, clock)
    return None if result is None else float(result.overdue_count)


def _library_ready(repo: Repository, settings: Settings, clock: Clock) -> float | None:
    result = get_library(repo, settings, clock)
    return None if result is None else float(result.ready_count)


# The closed registry: (source, field) -> latest-value accessor. None means "no value yet".
FIELDS: dict[tuple[str, str], Accessor] = {
    ("fuel", "petrol_dkk_per_liter"): _fuel_price,
    ("electricity", "dkk_per_kwh"): _electricity_price,
    ("whats_on", "upcoming_events"): _upcoming_events,
    ("whats_on", "upcoming_films"): _upcoming_films,
    ("library", "days_to_next_due"): _library_days_to_due,
    ("library", "overdue_count"): _library_overdue,
    ("library", "ready_count"): _library_ready,
}


class PredicateError(ValueError):
    """The predicate is outside the vocabulary; the message names the allowed values."""


def sources() -> list[str]:
    return sorted({s for s, _ in FIELDS})


def fields_for(source: str) -> list[str]:
    return sorted(f for s, f in FIELDS if s == source)


def vocabulary() -> dict[str, Any]:
    """The whole vocabulary, for error messages and for clients building a form."""
    return {
        "sources": {s: fields_for(s) for s in sources()},
        "comparators": list(COMPARATORS),
    }


@dataclass(frozen=True)
class Predicate:
    source: str
    field: str
    comparator: str
    threshold: float
    for_hours: float | None = None

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "source": self.source,
            "field": self.field,
            "comparator": self.comparator,
            "threshold": self.threshold,
        }
        if self.for_hours is not None:
            out["for_hours"] = self.for_hours
        return out

    def holds(self, value: float | None) -> bool:
        """Whether `value` satisfies the comparison; no value never does."""
        return value is not None and COMPARATORS[self.comparator](value, self.threshold)

    def current_value(self, repo: Repository, settings: Settings, clock: Clock) -> float | None:
        return FIELDS[(self.source, self.field)](repo, settings, clock)


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def parse_predicate(data: dict[str, Any]) -> Predicate:
    """Validate a raw predicate; raise PredicateError naming the allowed values on any problem."""
    allowed_sources = ", ".join(sources())
    source = data.get("source")
    if not isinstance(source, str) or source not in sources():
        raise PredicateError(f"unknown source {source!r}; allowed sources: {allowed_sources}")
    field = data.get("field")
    if not isinstance(field, str) or (source, field) not in FIELDS:
        raise PredicateError(
            f"unknown field {field!r} for source {source!r}; "
            f"allowed fields: {', '.join(fields_for(source))}"
        )
    comparator = data.get("comparator")
    if not isinstance(comparator, str) or comparator not in COMPARATORS:
        raise PredicateError(
            f"unknown comparator {comparator!r}; allowed comparators: {', '.join(COMPARATORS)}"
        )
    threshold = data.get("threshold")
    if not _is_number(threshold):
        raise PredicateError(f"threshold must be a number, got {threshold!r}")
    for_hours = data.get("for_hours")
    if for_hours is not None and (not _is_number(for_hours) or for_hours <= 0):
        raise PredicateError(f"for_hours must be a number greater than 0, got {for_hours!r}")
    return Predicate(
        source=source,
        field=field,
        comparator=comparator,
        threshold=float(threshold),  # type: ignore[arg-type]
        for_hours=None if for_hours is None else float(for_hours),
    )


def create_tripwire(
    repo: Repository, text: str, predicate: dict[str, Any], rearm: bool, at: datetime
) -> Tripwire:
    """Validate the predicate, then store the tripwire (open, not fired)."""
    text = text.strip()
    if not text:
        raise PredicateError("text must not be empty")
    parsed = parse_predicate(predicate)
    return repo.add_tripwire(text, parsed.source, parsed.to_json(), rearm, at)
