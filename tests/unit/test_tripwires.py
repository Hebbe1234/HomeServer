from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from homeserver.core.config import Settings
from homeserver.sources.base import Record
from homeserver.tripwires import FIELDS, PredicateError, parse_predicate, vocabulary
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)


def valid(**over: Any) -> dict[str, Any]:
    return {
        "source": "fuel",
        "field": "petrol_dkk_per_liter",
        "comparator": "<",
        "threshold": 13.5,
    } | over


@pytest.mark.parametrize("source,field", sorted(FIELDS))
def test_every_registered_field_is_valid(source: str, field: str) -> None:
    p = parse_predicate(valid(source=source, field=field, comparator=">=", threshold=2))
    assert (p.source, p.field, p.comparator, p.threshold, p.for_hours) == (
        source,
        field,
        ">=",
        2.0,
        None,
    )


def test_registry_covers_the_four_sources() -> None:
    assert set(vocabulary()["sources"]) == {"fuel", "electricity", "whats_on", "library"}


def test_for_hours_is_kept() -> None:
    p = parse_predicate(valid(for_hours=3))
    assert p.for_hours == 3.0
    assert p.to_json()["for_hours"] == 3.0


def test_unknown_source_lists_sources() -> None:
    with pytest.raises(PredicateError) as e:
        parse_predicate(valid(source="weather"))
    msg = str(e.value)
    assert "weather" in msg and "fuel" in msg and "library" in msg


def test_unknown_field_lists_fields_of_that_source() -> None:
    with pytest.raises(PredicateError) as e:
        parse_predicate(valid(field="nope"))
    assert "petrol_dkk_per_liter" in str(e.value)


def test_field_of_another_source_is_rejected() -> None:
    with pytest.raises(PredicateError, match="allowed fields"):
        parse_predicate(valid(field="overdue_count"))


def test_bad_comparator_lists_comparators() -> None:
    with pytest.raises(PredicateError) as e:
        parse_predicate(valid(comparator="~"))
    assert "<=" in str(e.value) and ">=" in str(e.value)


@pytest.mark.parametrize("threshold", ["13", None, True, [1]])
def test_threshold_must_be_a_number(threshold: object) -> None:
    with pytest.raises(PredicateError, match="threshold"):
        parse_predicate(valid(threshold=threshold))


@pytest.mark.parametrize("hours", [0, -1, "2", True])
def test_for_hours_must_be_positive_number(hours: object) -> None:
    with pytest.raises(PredicateError, match="for_hours"):
        parse_predicate(valid(for_hours=hours))


def test_missing_keys_are_rejected() -> None:
    with pytest.raises(PredicateError):
        parse_predicate({})


def test_holds() -> None:
    p = parse_predicate(valid())
    assert p.holds(13.0) and not p.holds(13.5) and not p.holds(None)


class Repo:
    """Just enough repository for the accessors."""

    def __init__(self, records: dict[tuple[str, str], list[Record]]) -> None:
        self.records = records

    def latest_record(self, source: str, kind: str) -> Record | None:
        rows = self.records.get((source, kind), [])
        return max(rows, key=lambda r: r.observed_at, default=None)

    def list_records(self, source: str, kind: str, since: datetime | None = None) -> list[Record]:
        return sorted(self.records.get((source, kind), []), key=lambda r: r.observed_at)

    def list_records_between(
        self, source: str, kind: str, start: datetime, end: datetime
    ) -> list[Record]:
        return [r for r in self.list_records(source, kind) if start <= r.observed_at < end]

    def get_status(self, source: str) -> None:
        return None


def settings() -> Settings:
    return Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0)


def value(source: str, field: str, repo: Repo) -> float | None:
    return FIELDS[(source, field)](repo, settings(), FixedClock(NOW))  # type: ignore[arg-type]


def test_accessors_return_none_without_data() -> None:
    for source, field in FIELDS:
        assert value(source, field, Repo({})) is None


def test_fuel_and_electricity_and_library_accessors() -> None:
    fuel = Record("fuel", "petrol_price", "a", {"label": "x", "dkk_per_liter": 13.2}, NOW)
    price = Record("electricity", "spot_price", "b", {"dkk_per_kwh": 0.8}, NOW)
    lib = Record(
        "library",
        "library_snapshot",
        "c",
        {
            "loans": [
                {"id": "1", "title": "A", "due": "2026-12-05"},
                {"id": "2", "title": "B", "due": "2026-12-01"},
            ],
            "reservations": [{"id": "r", "title": "C", "state": "ready"}],
        },
        NOW - timedelta(minutes=5),
    )
    repo = Repo(
        {
            ("fuel", "petrol_price"): [fuel],
            ("electricity", "spot_price"): [price],
            ("library", "library_snapshot"): [lib],
        }
    )
    assert value("fuel", "petrol_dkk_per_liter", repo) == 13.2
    assert value("electricity", "dkk_per_kwh", repo) == 0.8
    assert value("library", "overdue_count", repo) == 1
    assert value("library", "ready_count", repo) == 1
    assert value("library", "days_to_next_due", repo) == -2


# --- evaluate: latest value and the for_hours window over fake series ---

from homeserver.store.repo import Tripwire  # noqa: E402
from homeserver.tripwires import evaluate  # noqa: E402


def tw(**over: Any) -> Tripwire:
    return Tripwire(1, "t", "fuel", valid(**over), NOW, None, False, None)


def series(*pairs: tuple[float, float | None]) -> list[tuple[datetime, float | None]]:
    """(hours ago, value) pairs, given oldest first."""
    return [(NOW - timedelta(hours=h), v) for h, v in pairs]


def test_latest_value_below_threshold_fires_with_observed_value() -> None:
    assert evaluate(tw(), series((0, 13.0)), NOW) == 13.0


def test_latest_value_not_satisfying_does_not_fire() -> None:
    assert evaluate(tw(), series((1, 13.0), (0, 14.0)), NOW) is None


def test_threshold_edge_respects_comparator() -> None:
    assert evaluate(tw(), series((0, 13.5)), NOW) is None
    assert evaluate(tw(comparator="<="), series((0, 13.5)), NOW) == 13.5


def test_no_data_never_fires() -> None:
    assert evaluate(tw(), [], NOW) is None
    assert evaluate(tw(), series((0, None)), NOW) is None


def test_for_hours_needs_the_whole_window() -> None:
    held = series((3, 13.0), (2, 13.1), (1, 13.2), (0, 13.0))
    assert evaluate(tw(for_hours=2), held, NOW) == 13.0


def test_for_hours_broken_inside_window() -> None:
    broken = series((3, 13.0), (1.5, 14.0), (1, 13.2), (0, 13.0))
    assert evaluate(tw(for_hours=2), broken, NOW) is None


def test_for_hours_anchor_before_window_counts() -> None:
    assert evaluate(tw(for_hours=2), series((5, 13.0), (0, 13.0)), NOW) == 13.0
    assert evaluate(tw(for_hours=2), series((5, 14.0), (0, 13.0)), NOW) is None


def test_for_hours_not_observed_long_enough() -> None:
    assert evaluate(tw(for_hours=2), series((1, 13.0), (0, 13.0)), NOW) is None


def test_for_hours_gap_sample_breaks_the_window() -> None:
    gap = series((3, 13.0), (1, None), (0, 13.0))
    assert evaluate(tw(for_hours=2), gap, NOW) is None
