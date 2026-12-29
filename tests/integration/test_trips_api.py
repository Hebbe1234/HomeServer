from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.store.repo import Repository
from homeserver.trips import DEFAULT_PACKING
from tests.helpers import FixedClock

NOW = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)
TRIP = {
    "name": "Berlin",
    "destination": "Berlin",
    "start_date": "2027-03-12",
    "end_date": "2027-03-15",
}


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


async def call(app: FastAPI, method: str, url: str, **kw: object) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, url, **kw)  # type: ignore[arg-type]


async def test_trip_crud_round_trip(app: FastAPI) -> None:
    created = await call(app, "POST", "/trips", json=TRIP)
    assert created.status_code == 201
    trip = created.json()
    assert trip["name"] == "Berlin" and trip["lat"] is None
    assert trip["days_until"] == 11 and trip["status"] == "upcoming"

    listed = (await call(app, "GET", "/trips")).json()
    assert [t["id"] for t in listed] == [trip["id"]]

    patched = await call(app, "PATCH", f"/trips/{trip['id']}", json={"note": "train", "name": "B"})
    assert patched.status_code == 200
    assert patched.json()["note"] == "train" and patched.json()["name"] == "B"

    got = (await call(app, "GET", f"/trips/{trip['id']}")).json()
    assert got["note"] == "train"
    assert got["bookings"] == []
    assert len(got["pack"]) == len(DEFAULT_PACKING)

    assert (await call(app, "DELETE", f"/trips/{trip['id']}")).status_code == 204
    assert (await call(app, "GET", f"/trips/{trip['id']}")).status_code == 404
    assert (await call(app, "GET", "/trips")).json() == []


async def test_template_seeds_once_and_can_be_skipped(app: FastAPI) -> None:
    first = (await call(app, "POST", "/trips", json=TRIP)).json()
    detail = (await call(app, "GET", f"/trips/{first['id']}")).json()
    assert [i["text"] for i in detail["pack"]] == list(DEFAULT_PACKING)
    # reading or patching does not seed again
    await call(app, "PATCH", f"/trips/{first['id']}", json={"note": "x"})
    detail = (await call(app, "GET", f"/trips/{first['id']}")).json()
    assert len(detail["pack"]) == len(DEFAULT_PACKING)

    bare = (await call(app, "POST", "/trips", json={**TRIP, "template": False})).json()
    assert (await call(app, "GET", f"/trips/{bare['id']}")).json()["pack"] == []


@pytest.mark.parametrize(
    "patch",
    [
        {"end_date": "2027-03-11"},
        {"name": ""},
        {"start_date": "nonsense"},
    ],
)
async def test_invalid_trips_give_422(app: FastAPI, patch: dict[str, object]) -> None:
    resp = await call(app, "POST", "/trips", json={**TRIP, **patch})
    assert resp.status_code == 422
    assert (await call(app, "GET", "/trips")).json() == []


async def test_patch_rejects_end_before_start_and_unknown_is_404(app: FastAPI) -> None:
    trip = (await call(app, "POST", "/trips", json=TRIP)).json()
    bad = await call(app, "PATCH", f"/trips/{trip['id']}", json={"end_date": "2027-03-01"})
    assert bad.status_code == 422
    assert (await call(app, "PATCH", f"/trips/{trip['id']}", json={"lat": 100})).status_code == 422
    assert (await call(app, "PATCH", "/trips/999", json={"note": "x"})).status_code == 404
    assert (await call(app, "DELETE", "/trips/999")).status_code == 404


async def test_bookings_flow_and_cascade(app: FastAPI) -> None:
    trip = (await call(app, "POST", "/trips", json=TRIP)).json()
    url = f"/trips/{trip['id']}/bookings"
    made = await call(
        app,
        "POST",
        url,
        json={
            "kind": "hotel",
            "title": "Hotel Mitte",
            "reference": "R1",
            "starts_at": "2027-03-12T15:00:00+01:00",
        },
    )
    assert made.status_code == 201
    booking = made.json()
    assert booking["title"] == "Hotel Mitte" and booking["reference"] == "R1"
    detail = (await call(app, "GET", f"/trips/{trip['id']}")).json()
    assert [b["id"] for b in detail["bookings"]] == [booking["id"]]

    assert (
        await call(app, "POST", "/trips/999/bookings", json={"kind": "x", "title": "y"})
    ).status_code == 404
    assert (await call(app, "POST", url, json={"kind": "hotel", "title": ""})).status_code == 422
    assert (await call(app, "DELETE", f"{url}/{booking['id']}")).status_code == 204
    assert (await call(app, "DELETE", f"{url}/{booking['id']}")).status_code == 404


async def test_pack_items_flow(app: FastAPI) -> None:
    trip = (await call(app, "POST", "/trips", json={**TRIP, "template": False})).json()
    url = f"/trips/{trip['id']}/pack"
    one = (await call(app, "POST", url, json={"text": "Passport"})).json()
    two = (await call(app, "POST", url, json={"text": "Charger"})).json()
    assert (one["position"], two["position"]) == (0, 1) and one["packed"] is False

    toggled = await call(app, "PATCH", f"{url}/{one['id']}", json={"packed": True})
    assert toggled.status_code == 200 and toggled.json()["packed"] is True
    renamed = await call(app, "PATCH", f"{url}/{one['id']}", json={"text": "Passport + ID"})
    assert renamed.json()["text"] == "Passport + ID" and renamed.json()["packed"] is True

    assert (await call(app, "PATCH", f"{url}/999", json={"packed": True})).status_code == 404
    assert (await call(app, "POST", url, json={"text": " "})).status_code == 422
    assert (await call(app, "POST", "/trips/999/pack", json={"text": "x"})).status_code == 404
    assert (await call(app, "DELETE", f"{url}/{two['id']}")).status_code == 204
    assert (await call(app, "DELETE", f"{url}/{two['id']}")).status_code == 404
    pack = (await call(app, "GET", f"/trips/{trip['id']}")).json()["pack"]
    assert [i["text"] for i in pack] == ["Passport + ID"]
