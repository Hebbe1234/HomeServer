from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from homeserver import trips_weather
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
    geo: str | None
    start_date: date
    end_date: date
    note: str | None
    days_until: int
    status: TripStatus
    packed: int
    pack_total: int


class TripDayOut(BaseModel):
    day: date
    available: bool
    temp_min: float | None
    temp_max: float | None
    precipitation_mm: float | None
    weather_code: int | None


class TripWeatherOut(BaseModel):
    trip_id: int
    destination: str
    days: list[TripDayOut]


class TripDetailOut(TripOut):
    bookings: list[BookingOut]
    pack: list[PackOut]


def _today(request: Request) -> date:
    clock: Clock = request.app.state.clock
    return clock.now().date()


def _trip_out(repo: Repository, t: Trip, today: date) -> TripOut:
    pack = repo.list_trip_pack_items(t.id)
    return TripOut(
        id=t.id,
        name=t.name,
        destination=t.destination,
        lat=t.lat,
        lon=t.lon,
        geo=t.geo_state,
        start_date=t.start_date,
        end_date=t.end_date,
        note=t.note,
        days_until=days_until(t.start_date, today),
        status=status(t.start_date, t.end_date, today),
        packed=sum(1 for i in pack if i.packed),
        pack_total=len(pack),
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
        **_trip_out(repo, t, today).model_dump(),
        bookings=[_booking_out(b) for b in repo.list_trip_bookings(t.id)],
        pack=[_pack_out(i) for i in repo.list_trip_pack_items(t.id)],
    )


def _locate(repo: Repository, trip: Trip) -> Trip:
    """Geocode the destination once and store the result; a failing geocoder changes nothing."""
    try:
        found = trips_weather.geocode(trip.destination)
    except trips_weather.GeocodeError:
        located = repo.update_trip(trip.id, {"lat": None, "lon": None, "geo_state": None})
    else:
        if found is None:
            located = repo.update_trip(
                trip.id, {"lat": None, "lon": None, "geo_state": "not_found"}
            )
        else:
            located = repo.update_trip(
                trip.id, {"lat": found[0], "lon": found[1], "geo_state": "found"}
            )
    repo.session.commit()
    return located or trip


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
    trip = _locate(repo, trip)
    return _trip_out(repo, trip, _today(request))


@router.get("")
def list_trips(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> list[TripOut]:
    """All trips, soonest start first."""
    today = _today(request)
    return [_trip_out(repo, t, today) for t in repo.list_trips()]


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
    if "destination" in changes and "lat" not in changes and "lon" not in changes:
        trip = _locate(repo, trip)
    return _trip_out(repo, trip, _today(request))


@router.get("/{trip_id}/weather")
def trip_weather(
    trip_id: int, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> TripWeatherOut:
    """Forecast for the remaining trip days; days beyond 16 days are marked not available."""
    trip = _require(repo, trip_id)
    if trip.lat is None or trip.lon is None:
        raise HTTPException(status_code=409, detail="destination has no coordinates")
    clock: Clock = request.app.state.clock
    try:
        days = trips_weather.destination_forecast(
            trip.lat, trip.lon, trip.start_date, trip.end_date, clock.now()
        )
    except trips_weather.ForecastError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    return TripWeatherOut(
        trip_id=trip.id,
        destination=trip.destination,
        days=[
            TripDayOut(
                day=d.day,
                available=d.available,
                temp_min=d.temp_min,
                temp_max=d.temp_max,
                precipitation_mm=d.precipitation_mm,
                weather_code=d.weather_code,
            )
            for d in days
        ],
    )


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
