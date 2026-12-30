from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from homeserver.sources.parcels.client import ParcelsFetchError, TrackInfo
from homeserver.sources.parcels.source import ParcelsSource
from homeserver.store.repo import Parcel, Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


class FakeClient:
    def __init__(self) -> None:
        self.registered: list[tuple[str, str | None]] = []
        self.tracked: list[str] = []
        self.infos: dict[str, TrackInfo | Exception] = {}
        self.register_error: Exception | None = None

    async def register(self, number: str, carrier: str | None) -> str | None:
        if self.register_error:
            raise self.register_error
        self.registered.append((number, carrier))
        return "3011"

    async def track(self, number: str, carrier: str | None) -> TrackInfo:
        self.tracked.append(number)
        got = self.infos[number]
        if isinstance(got, Exception):
            raise got
        return got


def make(session: Session, client: FakeClient, clock: FixedClock) -> ParcelsSource:
    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    return ParcelsSource(open_repo, client, clock)


def info(status: str, **kw: object) -> TrackInfo:
    base: dict[str, object] = {
        "status": status,
        "status_text": "text",
        "eta": NOW + timedelta(days=1),
        "last_event_at": NOW - timedelta(hours=1),
        "carrier": "3011",
    }
    return TrackInfo(**(base | kw))  # type: ignore[arg-type]


def only(repo: Repository) -> Parcel:
    (p,) = repo.list_parcels()
    return p


def test_source_shape() -> None:
    s = ParcelsSource(lambda: None, FakeClient(), FixedClock(NOW))  # type: ignore[arg-type]
    assert (s.name, s.interval_minutes) == ("parcels", 120)


async def test_parcel_moves_through_the_states(session: Session) -> None:
    repo = Repository(session)
    repo.add_parcel("AB12345", "Shoes", NOW - timedelta(days=2))
    fake, clock = FakeClient(), FixedClock(NOW)
    src = make(session, fake, clock)

    fake.infos["AB12345"] = info("InTransit")
    assert await src.fetch() == []
    p = only(repo)
    assert (p.status, p.status_text, p.carrier) == ("in_transit", "text", "3011")
    assert p.eta == NOW + timedelta(days=1) and p.delivered_at is None
    assert p.last_event_at == NOW - timedelta(hours=1)
    assert fake.registered == [("AB12345", None)]

    fake.infos["AB12345"] = info("OutForDelivery")
    await src.fetch()
    assert only(repo).status == "out_for_delivery"
    assert len(fake.registered) == 1  # registered once, on first poll

    clock.advance(timedelta(hours=3))
    fake.infos["AB12345"] = info("Delivered")
    await src.fetch()
    p = only(repo)
    assert p.status == "delivered" and p.delivered_at == clock.now()

    # Delivered parcels are never polled again, and delivered_at is not moved.
    fake.tracked.clear()
    clock.advance(timedelta(hours=2))
    await src.fetch()
    assert fake.tracked == [] and only(repo).delivered_at == NOW + timedelta(hours=3)


async def test_archived_parcels_are_not_polled(session: Session) -> None:
    repo = Repository(session)
    p = repo.add_parcel("AB12345", "", NOW)
    assert p is not None
    repo.update_parcel(p.id, {"archived": True})
    fake = FakeClient()
    await make(session, fake, FixedClock(NOW)).fetch()
    assert fake.tracked == [] and fake.registered == []


@pytest.mark.parametrize("error", [ParcelsFetchError("HTTP 429"), ParcelsFetchError("HTTP 503")])
async def test_failure_keeps_the_previous_status_and_fails_the_run(
    session: Session, error: Exception
) -> None:
    repo = Repository(session)
    repo.add_parcel("AB12345", "", NOW)
    repo.add_parcel("CD67890", "", NOW)
    fake, clock = FakeClient(), FixedClock(NOW)
    src = make(session, fake, clock)
    fake.infos |= {"AB12345": info("InTransit"), "CD67890": info("InTransit")}
    await src.fetch()

    fake.infos["AB12345"] = error
    fake.infos["CD67890"] = info("OutForDelivery")
    with pytest.raises(ParcelsFetchError):
        await src.fetch()
    states = {p.tracking_number: p.status for p in repo.list_parcels()}
    # The failing parcel keeps its status; the other one was still updated.
    assert states == {"AB12345": "in_transit", "CD67890": "out_for_delivery"}


async def test_registration_failure_leaves_unknown_and_is_retried(session: Session) -> None:
    repo = Repository(session)
    repo.add_parcel("AB12345", "", NOW)
    fake, clock = FakeClient(), FixedClock(NOW)
    src = make(session, fake, clock)
    fake.register_error = ParcelsFetchError("rejected -18019903")
    with pytest.raises(ParcelsFetchError):
        await src.fetch()
    assert only(repo).status == "unknown" and fake.tracked == []

    fake.register_error = None
    fake.infos["AB12345"] = info("InfoReceived")
    await src.fetch()
    assert only(repo).status == "registered" and fake.registered == [("AB12345", None)]


async def test_delivered_parcels_are_archived_after_seven_days(session: Session) -> None:
    repo = Repository(session)
    repo.add_parcel("AB12345", "", NOW)
    fake, clock = FakeClient(), FixedClock(NOW)
    src = make(session, fake, clock)
    fake.infos["AB12345"] = info("Delivered")
    await src.fetch()
    clock.advance(timedelta(days=6, hours=23))
    await src.fetch()
    assert only(repo).archived is False
    clock.advance(timedelta(hours=2))
    await src.fetch()
    assert only(repo).archived is True
