from datetime import UTC, datetime, timedelta

import pytest

from homeserver.standing_orders import Promise
from homeserver.standing_orders_check import verdict

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)


def promise(
    source: str | None = None,
    fire: datetime | None = None,
    kind: str = "tripwire",
    error: bool = False,
) -> Promise:
    return Promise("k:1", kind, "t", fire, source, None, error)


@pytest.mark.parametrize(
    ("p", "stale", "expected"),
    [
        (promise(), {}, "armed"),
        (promise("fuel"), {"fuel": False}, "armed"),
        (promise("fuel"), {"fuel": True}, "waiting_on_stale_source"),
        (promise("fuel"), {}, "orphaned"),
        (promise(fire=NOW + timedelta(days=1)), {}, "armed"),
        (promise(fire=NOW - timedelta(minutes=1)), {}, "overdue"),
        (promise("fuel", NOW - timedelta(days=1)), {"fuel": True}, "waiting_on_stale_source"),
        (promise("gone", NOW - timedelta(days=1)), {}, "orphaned"),
        (promise(fire=NOW - timedelta(days=3), kind="rhythm"), {}, "armed"),
        (promise(error=True), {}, "orphaned"),
    ],
)
def test_verdict_table(p: Promise, stale: dict[str, bool], expected: str) -> None:
    assert verdict(p, stale, NOW) == expected
