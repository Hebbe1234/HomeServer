from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from homeserver.api.films import get_repo
from homeserver.core.clock import Clock
from homeserver.store.repo import Repository, Trip, TripBooking, TripPackItem
from homeserver.trips import DEFAULT_PACKING, TripStatus, days_until, status

router = APIRouter(prefix="/trips")


class TripIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    destination: str = Field(min_length=1, max_length=200)
    start_date: date
    end_date: date
    note: str | None = None
    template: bool = True


class TripPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    destination: str | None = Field(default=None, min_length=1, max_length=200)
    start_date: date | None = None
    end_date: date | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    note: str | None = None


class BookingIn(BaseModel):
    kind: str = Field(min_length=1, max_length=50)
    title: str = Field(min_length=1, max_length=200)
    reference: str | None = Field(default=None, max_length=100)
    starts_at: datetime | None = None
    note: str | None = None


class PackIn(BaseModel):
    text: str = Field(min_length=1, max_length=200)


class PackPatch(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=200)
    packed: bool | None = None


class BookingOut(BaseModel):
    id: int
    kind: str
    title: str
    reference: str | None
    starts_at: datetime | None
    note: str | None


class PackOut(BaseModel):
    id: int
    text: str
    packed: bool
    position: int


class TripOut(BaseModel):
    id: int
    name: str
    destination: str
    lat: float | None
    lon: float | None
    start_date: date
    end_date: date
    note: str | None
    days_until: int
    status: TripStatus


class TripDetailOut(TripOut):
    bookings: list[BookingOut]
    pack: list[PackOut]


def _today(request: Request) -> date:
    clock: Clock = request.app.state.clock
    return clock.now().date()


def _trip_out(t: Trip, today: date) -> TripOut:
    return TripOut(
        id=t.id,
        name=t.name,
        destination=t.destination,
        lat=t.lat,
        lon=t.lon,
        start_date=t.start_date,
        end_date=t.end_date,
        note=t.note,
        days_until=days_until(t.start_date, today),
        status=status(t.start_date, t.end_date, today),
    )


def _booking_out(b: TripBooking) -> BookingOut:
    return BookingOut(
        id=b.id,
        kind=b.kind,
        title=b.title,
        reference=b.reference,
        starts_at=b.starts_at,
        note=b.note,
    )


def _pack_out(i: TripPackItem) -> PackOut:
    return PackOut(id=i.id, text=i.text, packed=i.packed, position=i.position)


def _detail(repo: Repository, t: Trip, today: date) -> TripDetailOut:
    return TripDetailOut(
        **_trip_out(t, today).model_dump(),
        bookings=[_booking_out(b) for b in repo.list_trip_bookings(t.id)],
        pack=[_pack_out(i) for i in repo.list_trip_pack_items(t.id)],
    )


def _require(repo: Repository, trip_id: int) -> Trip:
    trip = repo.get_trip(trip_id)
    if trip is None:
        raise HTTPException(status_code=404, detail="unknown trip")
    return trip


@router.post("", status_code=201)
def add_trip(
    body: TripIn, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> TripOut:
    clock: Clock = request.app.state.clock
    try:
        trip = repo.add_trip(
            body.name,
            body.destination,
            body.start_date,
            body.end_date,
            body.note,
            DEFAULT_PACKING if body.template else (),
            clock.now(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    repo.session.commit()
    return _trip_out(trip, _today(request))


@router.get("")
def list_trips(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> list[TripOut]:
    """All trips, soonest start first."""
    today = _today(request)
    return [_trip_out(t, today) for t in repo.list_trips()]


@router.get("/{trip_id}")
def get_trip(
    trip_id: int, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> TripDetailOut:
    return _detail(repo, _require(repo, trip_id), _today(request))


@router.patch("/{trip_id}")
def patch_trip(
    trip_id: int,
    body: TripPatch,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
) -> TripOut:
    changes = {k: getattr(body, k) for k in body.model_fields_set}
    for key in ("name", "destination", "start_date", "end_date"):
        if key in changes and changes[key] is None:
            raise HTTPException(status_code=422, detail=f"{key} must not be null")
    try:
        trip = repo.update_trip(trip_id, changes)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if trip is None:
        raise HTTPException(status_code=404, detail="unknown trip")
    repo.session.commit()
    return _trip_out(trip, _today(request))


@router.delete("/{trip_id}", status_code=204)
def delete_trip(trip_id: int, repo: Annotated[Repository, Depends(get_repo)]) -> Response:
    if not repo.delete_trip(trip_id):
        raise HTTPException(status_code=404, detail="unknown trip")
    repo.session.commit()
    return Response(status_code=204)


@router.post("/{trip_id}/bookings", status_code=201)
def add_booking(
    trip_id: int, body: BookingIn, repo: Annotated[Repository, Depends(get_repo)]
) -> BookingOut:
    _require(repo, trip_id)
    try:
        booking = repo.add_trip_booking(
            trip_id, body.kind, body.title, body.reference, body.starts_at, body.note
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    repo.session.commit()
    return _booking_out(booking)


@router.delete("/{trip_id}/bookings/{booking_id}", status_code=204)
def delete_booking(
    trip_id: int, booking_id: int, repo: Annotated[Repository, Depends(get_repo)]
) -> Response:
    if not repo.delete_trip_booking(trip_id, booking_id):
        raise HTTPException(status_code=404, detail="unknown booking")
    repo.session.commit()
    return Response(status_code=204)


@router.post("/{trip_id}/pack", status_code=201)
def add_pack_item(
    trip_id: int, body: PackIn, repo: Annotated[Repository, Depends(get_repo)]
) -> PackOut:
    _require(repo, trip_id)
    try:
        item = repo.add_trip_pack_item(trip_id, body.text)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    repo.session.commit()
    return _pack_out(item)


@router.patch("/{trip_id}/pack/{item_id}")
def patch_pack_item(
    trip_id: int,
    item_id: int,
    body: PackPatch,
    repo: Annotated[Repository, Depends(get_repo)],
) -> PackOut:
    changes = {k: v for k in body.model_fields_set if (v := getattr(body, k)) is not None}
    try:
        item = repo.update_trip_pack_item(trip_id, item_id, changes)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if item is None:
        raise HTTPException(status_code=404, detail="unknown pack item")
    repo.session.commit()
    return _pack_out(item)


@router.delete("/{trip_id}/pack/{item_id}", status_code=204)
def delete_pack_item(
    trip_id: int, item_id: int, repo: Annotated[Repository, Depends(get_repo)]
) -> Response:
    if not repo.delete_trip_pack_item(trip_id, item_id):
        raise HTTPException(status_code=404, detail="unknown pack item")
    repo.session.commit()
    return Response(status_code=204)
