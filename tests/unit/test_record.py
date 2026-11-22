from datetime import UTC, datetime, timedelta, timezone

import pytest

from homeserver.sources.base import Record


def make(observed_at: datetime) -> Record:
    return Record("weather", "current", "home", {}, observed_at)


def test_naive_observed_at_is_rejected() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        make(datetime(2026, 11, 22, 12, 0))


def test_aware_observed_at_is_normalised_to_utc() -> None:
    plus_two = timezone(timedelta(hours=2))
    record = make(datetime(2026, 11, 22, 14, 0, tzinfo=plus_two))

    assert record.observed_at == datetime(2026, 11, 22, 12, 0, tzinfo=UTC)
    assert record.observed_at.utcoffset() == timedelta(0)
    assert record.observed_at.tzinfo is UTC
