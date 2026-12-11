from datetime import UTC, date, datetime, timedelta

from homeserver.api.rhythms import OverdueCache

T0 = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)
DAY = date(2026, 12, 11)


def _counting():
    calls = []

    def compute():
        calls.append(1)
        return ([], [f"run {len(calls)}"])

    return calls, compute


def test_second_call_within_five_minutes_is_a_hit() -> None:
    cache, (calls, compute) = OverdueCache(), _counting()
    first = cache.get(T0, DAY, compute)
    second = cache.get(T0 + timedelta(minutes=4, seconds=59), DAY, compute)
    assert first == second == ([], ["run 1"])
    assert len(calls) == 1


def test_expires_after_five_minutes() -> None:
    cache, (calls, compute) = OverdueCache(), _counting()
    cache.get(T0, DAY, compute)
    assert cache.get(T0 + timedelta(minutes=5), DAY, compute) == ([], ["run 2"])
    assert len(calls) == 2


def test_a_new_local_day_is_a_miss() -> None:
    cache, (calls, compute) = OverdueCache(), _counting()
    cache.get(T0, DAY, compute)
    cache.get(T0 + timedelta(minutes=1), DAY + timedelta(days=1), compute)
    assert len(calls) == 2


def test_clear_invalidates() -> None:
    cache, (calls, compute) = OverdueCache(), _counting()
    cache.get(T0, DAY, compute)
    cache.clear()
    cache.get(T0, DAY, compute)
    assert len(calls) == 2
