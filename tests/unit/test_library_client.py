from datetime import date

import pytest

from homeserver.sources.library.client import (
    FakeLibraryClient,
    LibraryAuthError,
    LibrarySnapshot,
    Loan,
    Reservation,
)


async def test_fake_returns_snapshot_and_counts_calls() -> None:
    snapshot = LibrarySnapshot(
        loans=[Loan(id="l1", title="Book", due=date(2026, 12, 1))],
        reservations=[Reservation(id="r1", title="Other", state="ready", pickup_by=None)],
    )
    client = FakeLibraryClient(snapshot)
    assert await client.fetch() == snapshot
    assert await client.fetch() == snapshot
    assert client.calls == 2


async def test_fake_raises_configured_error() -> None:
    client = FakeLibraryClient(error=LibraryAuthError("bad login"))
    with pytest.raises(LibraryAuthError, match="bad login"):
        await client.fetch()
    assert client.calls == 1


async def test_fake_default_is_empty_snapshot() -> None:
    assert await FakeLibraryClient().fetch() == LibrarySnapshot(loans=[], reservations=[])
