from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.guest_mode import ManualGuest, save_manual
from homeserver.main import create_app
from homeserver.sources.base import Record, SourceRegistry
from homeserver.sources.library.client import (
    FakeLibraryClient,
    LibraryAuthError,
    LibrarySnapshot,
    Loan,
    RenewOutcome,
)
from homeserver.sources.library.source import LibrarySource
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

T0 = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(T0 + timedelta(minutes=5))


@pytest.fixture
def app(database_url: str, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=57.0488, home_lon=9.9217)
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


def _store(
    session: Session,
    observed_at: datetime,
    loans: list[dict[str, object]],
    reservations: list[dict[str, object]],
) -> None:
    Repository(session).upsert_record(
        Record(
            "library",
            "library_snapshot",
            "snapshot",
            {"loans": loans, "reservations": reservations},
            observed_at,
        )
    )
    session.flush()


async def get_library(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/library")


async def test_404_before_first_fetch(app: FastAPI) -> None:
    response = await get_library(app)

    assert response.status_code == 404
    assert response.json() == {"detail": "no library data yet"}


async def test_returns_snapshot_with_counts_and_flags(app: FastAPI, session: Session) -> None:
    _store(
        session,
        T0,
        [
            {"id": "l2", "title": "rec-2", "due": "2026-11-30"},
            {"id": "l1", "title": "rec-1", "due": "2026-11-20"},
        ],
        [
            {"id": "r1", "title": "rec-3", "state": "ready", "pickup_by": "2026-11-28"},
            {"id": "r2", "title": "rec-4", "state": "waiting", "pickup_by": None},
        ],
    )

    response = await get_library(app)

    assert response.status_code == 200
    body = response.json()
    # Backward compatible: every pre-existing field keeps its shape and value.
    assert [{k: x[k] for k in ("id", "title", "due", "overdue")} for x in body["loans"]] == [
        {"id": "l1", "title": "rec-1", "due": "2026-11-20", "overdue": True},
        {"id": "l2", "title": "rec-2", "due": "2026-11-30", "overdue": False},
    ]
    assert [
        {k: x[k] for k in ("id", "title", "state", "pickup_by")} for x in body["reservations"]
    ] == [
        {"id": "r1", "title": "rec-3", "state": "ready", "pickup_by": "2026-11-28"},
        {"id": "r2", "title": "rec-4", "state": "waiting", "pickup_by": None},
    ]
    assert body["next_due"] == "2026-11-20"
    assert body["overdue_count"] == 1
    assert body["ready_count"] == 1
    assert body["reservations_total"] == 2
    assert body["loans_total"] == 2
    assert body["as_of"] == "2026-11-22T10:00:00Z"
    assert body["stale"] is False
    # Old payloads without the detail keys give null details.
    assert body["loans"][0]["loan_type"] is None
    assert body["loans"][0]["renewal_reasons"] is None
    assert body["reservations"][0]["number_in_queue"] is None


async def test_returns_loan_and_reservation_details(app: FastAPI, session: Session) -> None:
    _store(
        session,
        T0,
        [
            {
                "id": "l1",
                "title": "Fjern",
                "due": "2026-11-30",
                "loan_date": "2026-11-01",
                "renewable": False,
                "renewal_reasons": ["deniedReserved"],
                "loan_type": "interlibrary",
                "author": "Au",
            }
        ],
        [
            {
                "id": "r1",
                "title": "T",
                "state": "waiting",
                "pickup_by": None,
                "number_in_queue": 3,
                "pickup_branch": "FAKE",
                "reserved_on": "2026-11-12",
            },
            {"id": "r2", "title": "U", "state": "ready", "pickup_by": "2026-11-28"},
        ],
    )

    body = (await get_library(app)).json()

    assert body["loans"][0] == {
        "id": "l1",
        "title": "Fjern",
        "due": "2026-11-30",
        "overdue": False,
        "loan_date": "2026-11-01",
        "renewable": False,
        "renewal_reasons": ["deniedReserved"],
        "loan_type": "interlibrary",
        "author": "Au",
    }
    assert body["reservations"][0]["number_in_queue"] == 3
    assert body["reservations"][0]["pickup_branch"] == "FAKE"
    assert body["reservations"][0]["reserved_on"] == "2026-11-12"
    assert body["reservations"][1]["number_in_queue"] is None
    assert body["reservations"][1]["pickup_branch"] is None


async def test_empty_snapshot_is_200_with_zeros(app: FastAPI, session: Session) -> None:
    _store(session, T0, [], [])

    response = await get_library(app)

    assert response.status_code == 200
    body = response.json()
    assert body["loans"] == []
    assert body["reservations"] == []
    assert body["next_due"] is None
    assert (body["overdue_count"], body["ready_count"], body["reservations_total"]) == (0, 0, 0)


async def test_stale_flag_after_max_age(app: FastAPI, session: Session, clock: FixedClock) -> None:
    _store(session, T0, [], [])
    clock.advance(timedelta(minutes=1440))

    response = await get_library(app)

    assert response.json()["stale"] is True


def _store_forecast(session: Session) -> None:
    rows = [
        {"time": f"2026-11-23T{h:02d}:00", "temp_c": 6.0, "precip_mm": 0.0, "wind_kmh": 10.0}
        for h in range(8, 15)
    ]
    Repository(session).upsert_record(
        Record(
            "weather_forecast", "forecast_snapshot", "f", {"model": "best_match", "hours": rows}, T0
        )
    )
    session.flush()


async def test_errand_walk_line_when_a_walk_fits(app: FastAPI, session: Session) -> None:
    _store(session, T0, [{"id": "l1", "title": "Bog", "due": "2026-11-24"}], [])
    _store_forecast(session)

    body = (await get_library(app)).json()

    assert body["errand_walk"].startswith("Errand walk tomorrow 09:00-")
    assert "return Bog" in body["errand_walk"]


async def test_errand_walk_absent_without_a_suggestion(app: FastAPI, session: Session) -> None:
    _store(session, T0, [{"id": "l1", "title": "Bog", "due": "2026-11-24"}], [])  # no forecast

    body = (await get_library(app)).json()

    assert "errand_walk" not in body
    assert body["loans_total"] == 1


async def test_loans_carry_loan_forecast(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    for i in (1, 2, 3):
        repo.upsert_record(
            Record(
                "storygraph",
                "book",
                f"done-{i}",
                {
                    "title": f"Done {i}",
                    "read_status": "read",
                    "pages": 198,
                    "dates_read": f"2026/09/{i:02d}-2026/09/{i + 9:02d}",
                },
                T0,
            )
        )
    repo.upsert_record(
        Record(
            "storygraph",
            "book",
            "now",
            {
                "title": "rec-1",
                "read_status": "currently-reading",
                "pages": 400,
                "progress_pages": 200,
            },
            T0,
        )
    )
    _store(session, T0, [{"id": "l1", "title": "rec-1", "due": "2026-11-28"}], [])

    response = await get_library(app)

    forecast = response.json()["loans"][0]["loan_forecast"]
    assert forecast["verdict"] == "behind"
    assert forecast["renew_by"] == "2026-11-28"
    assert forecast["progress_known"] is True


LOAN = {"id": "1001", "title": "Bog", "due": "2026-11-29", "renewable": True}


def _renew_app(
    database_url: str, session: Session, clock: FixedClock, client: FakeLibraryClient | None
) -> FastAPI:
    settings = Settings(database_url=database_url, home_lat=57.0488, home_lon=9.9217)
    registry = SourceRegistry()
    if client is not None:
        registry.register(LibrarySource(client, [], 360, 1440, now=clock.now))
    app = create_app(settings, clock=clock, registry=registry)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


async def _renew(app: FastAPI, loan_id: str = "1001") -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.post(f"/library/loans/{loan_id}/renew")


def _answer(statuses: list[str], due: date, *, reread: bool = True) -> FakeLibraryClient:
    client = FakeLibraryClient()
    snapshot = LibrarySnapshot(loans=[Loan("1001", "Bog", due, renewable=True)])
    client.outcome = RenewOutcome(statuses, due, snapshot if reread else None)
    return client


@pytest.mark.parametrize("reread", [True, False])
async def test_renew_updates_the_stored_due_date(
    database_url: str, session: Session, clock: FixedClock, reread: bool
) -> None:
    _store(session, T0, [LOAN], [])
    client = _answer(["renewed"], date(2026, 12, 27), reread=reread)
    app = _renew_app(database_url, session, clock, client)

    response = await _renew(app)

    assert response.status_code == 200
    assert response.json() == {
        "renewed": True,
        "reasons": [],
        "due": "2026-12-27",
        "previous_due": "2026-11-29",
    }
    assert (await get_library(app)).json()["loans"][0]["due"] == "2026-12-27"


async def test_renew_refusal_carries_the_reason(
    database_url: str, session: Session, clock: FixedClock
) -> None:
    _store(session, T0, [LOAN], [])
    client = _answer(["deniedReserved"], date(2026, 11, 29))
    response = await _renew(_renew_app(database_url, session, clock, client))

    assert response.json()["renewed"] is False
    assert response.json()["reasons"] == ["deniedReserved"]


async def test_renew_unknown_loan_is_404_without_a_login(
    database_url: str, session: Session, clock: FixedClock
) -> None:
    _store(session, T0, [LOAN], [])
    client = FakeLibraryClient()
    response = await _renew(_renew_app(database_url, session, clock, client), "9999")

    assert response.status_code == 404
    assert client.calls == 0


async def test_renew_is_403_for_guests(
    database_url: str, session: Session, clock: FixedClock
) -> None:
    _store(session, T0, [LOAN], [])
    save_manual(Repository(session), ManualGuest(True, clock.now() + timedelta(hours=1)), T0)
    client = FakeLibraryClient()
    response = await _renew(_renew_app(database_url, session, clock, client))

    assert response.status_code == 403
    assert client.calls == 0


async def test_renew_is_503_without_a_library_source(
    database_url: str, session: Session, clock: FixedClock
) -> None:
    response = await _renew(_renew_app(database_url, session, clock, None))

    assert response.status_code == 503


async def test_renew_failure_is_502_without_details(
    database_url: str, session: Session, clock: FixedClock
) -> None:
    _store(session, T0, [LOAN], [])
    client = FakeLibraryClient(error=httpx.ReadTimeout("secret detail"))
    response = await _renew(_renew_app(database_url, session, clock, client))

    assert response.status_code == 502
    assert "secret" not in response.text


async def test_renew_rejected_login_is_503(
    database_url: str, session: Session, clock: FixedClock
) -> None:
    _store(session, T0, [LOAN], [])
    client = FakeLibraryClient(error=LibraryAuthError("denied"))
    response = await _renew(_renew_app(database_url, session, clock, client))

    assert response.status_code == 503
    assert response.json() == {"detail": "library login failed"}
