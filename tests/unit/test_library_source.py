from datetime import UTC, date, datetime

import pytest
from pydantic import SecretStr

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.library.client import (
    FakeLibraryClient,
    LibraryAuthError,
    LibrarySnapshot,
    Loan,
    Reservation,
)
from homeserver.sources.library.source import SNAPSHOT_KIND, LibrarySource

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
SECRETS = ["0000000000", "0000"]


def _source(client: FakeLibraryClient) -> LibrarySource:
    return LibrarySource(client, SECRETS, 360, 1440, now=lambda: NOW)


async def test_fetch_returns_one_snapshot_record() -> None:
    client = FakeLibraryClient(
        LibrarySnapshot(
            loans=[
                Loan(
                    id="l1",
                    title="Bog",
                    due=date(2026, 12, 1),
                    loan_date=date(2026, 11, 3),
                    renewable=False,
                    renewal_reasons=["deniedReserved"],
                    loan_type="interlibrary",
                    author="Forfatter",
                )
            ],
            reservations=[
                Reservation(
                    id="r1",
                    title="Anden",
                    state="ready",
                    pickup_by=date(2026, 12, 5),
                    number_in_queue=0,
                    pickup_branch="FAKE",
                    reserved_on=date(2026, 11, 10),
                ),
                Reservation(id="r2", title="Tredje", state="waiting", pickup_by=None),
            ],
        )
    )
    records = await _source(client).fetch()
    assert len(records) == 1
    record = records[0]
    assert (record.source, record.kind) == ("library", SNAPSHOT_KIND)
    assert record.external_id == NOW.isoformat()
    assert record.observed_at == NOW
    assert record.payload == {
        "loans": [
            {
                "id": "l1",
                "title": "Bog",
                "due": "2026-12-01",
                "loan_date": "2026-11-03",
                "renewable": False,
                "renewal_reasons": ["deniedReserved"],
                "loan_type": "interlibrary",
                "author": "Forfatter",
            }
        ],
        "reservations": [
            {
                "id": "r1",
                "title": "Anden",
                "state": "ready",
                "pickup_by": "2026-12-05",
                "number_in_queue": 0,
                "pickup_branch": "FAKE",
                "reserved_on": "2026-11-10",
            },
            {
                "id": "r2",
                "title": "Tredje",
                "state": "waiting",
                "pickup_by": None,
                "number_in_queue": None,
                "pickup_branch": None,
                "reserved_on": None,
            },
        ],
    }


async def test_empty_snapshot_still_records() -> None:
    records = await _source(FakeLibraryClient()).fetch()
    assert len(records) == 1
    assert records[0].payload == {"loans": [], "reservations": []}


async def test_error_message_is_scrubbed() -> None:
    source = _source(FakeLibraryClient(error=RuntimeError("bad 0000000000 pin 0000")))
    with pytest.raises(RuntimeError) as info:
        await source.fetch()
    assert str(info.value) == "bad *** pin ***"
    assert info.value.__cause__ is None
    assert info.value.__suppress_context__ is True


async def test_auth_error_stops_retrying() -> None:
    client = FakeLibraryClient(error=LibraryAuthError("denied"))
    source = _source(client)
    with pytest.raises(LibraryAuthError):
        await source.fetch()
    with pytest.raises(LibraryAuthError, match="restart the hub"):
        await source.fetch()
    assert client.calls == 1


async def test_auth_error_message_scrubbed() -> None:
    source = _source(FakeLibraryClient(error=LibraryAuthError("login 0000000000/0000 failed")))
    with pytest.raises(LibraryAuthError) as info:
        await source.fetch()
    assert str(info.value) == "login ***/*** failed"
    assert info.value.__cause__ is None


def test_source_attributes() -> None:
    source = LibrarySource(FakeLibraryClient(), SECRETS, 10, 30)
    assert (source.name, source.interval_minutes, source.max_age_minutes) == ("library", 10, 30)


def test_registry_registers_library_with_credentials() -> None:
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        library_card=SecretStr("0000000000"),
        library_pin=SecretStr("0000"),
    )
    assert "library" in [s.name for s in default_registry(settings).all()]


def test_registry_skips_library_without_credentials() -> None:
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
    )
    assert "library" not in [s.name for s in default_registry(settings).all()]


async def test_renew_returns_outcome_and_snapshot_record() -> None:
    client = FakeLibraryClient()
    outcome, records = await _source(client).renew("l1")
    assert client.renewed == ["l1"]
    assert outcome.statuses == ["renewed"]
    assert [r.kind for r in records] == [SNAPSHOT_KIND]


async def test_renew_rejected_login_stops_further_calls() -> None:
    client = FakeLibraryClient(error=LibraryAuthError("login 0000000000 failed"))
    source = _source(client)
    with pytest.raises(LibraryAuthError) as exc:
        await source.renew("l1")
    assert "0000000000" not in str(exc.value)
    with pytest.raises(LibraryAuthError):
        await source.renew("l1")
    with pytest.raises(LibraryAuthError):
        await source.fetch()
    assert client.calls == 1


async def test_renew_errors_are_scrubbed() -> None:
    source = _source(FakeLibraryClient(error=RuntimeError("bad 0000000000 pin 0000")))
    with pytest.raises(RuntimeError) as exc:
        await source.renew("l1")
    assert "0000" not in str(exc.value)
