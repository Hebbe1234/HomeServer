from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

import httpx
import pytest
import respx
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver import trips_weather
from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.store.repo import Repository
from homeserver.trips import DEFAULT_PACKING
from tests.helpers import FixedClock

NOW = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)
GEO = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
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


pytestmark = pytest.mark.respx(assert_all_called=False)


@pytest.fixture(autouse=True)
def _geocoder_down(respx_mock: respx.MockRouter) -> None:
    """Tests that do not care about coordinates see a failing geocoder and stay offline."""
    respx_mock.get(GEO).mock(return_value=httpx.Response(503))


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


async def test_create_fills_coordinates_from_the_geocoder(
    app: FastAPI, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.get(GEO).mock(
        return_value=httpx.Response(
            200, json={"results": [{"latitude": 52.52, "longitude": 13.41}]}
        )
    )
    trip = (await call(app, "POST", "/trips", json=TRIP)).json()
    assert (trip["lat"], trip["lon"], trip["geo"]) == (52.52, 13.41, "found")
    assert route.call_count == 1
    assert "55.68" not in str(route.calls[0].request.url)


async def test_failing_geocoder_still_saves_the_trip(
    app: FastAPI, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(GEO).mock(return_value=httpx.Response(503))
    resp = await call(app, "POST", "/trips", json=TRIP)
    assert resp.status_code == 201
    trip = resp.json()
    assert (trip["lat"], trip["lon"], trip["geo"]) == (None, None, None)
    assert len((await call(app, "GET", "/trips")).json()) == 1


async def test_miss_is_stored_and_retried_by_editing_the_destination(
    app: FastAPI, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(GEO).mock(return_value=httpx.Response(200, json={}))
    trip = (await call(app, "POST", "/trips", json=TRIP)).json()
    assert trip["geo"] == "not_found" and trip["lat"] is None
    # an unrelated edit does not call the geocoder again
    await call(app, "PATCH", f"/trips/{trip['id']}", json={"note": "x"})
    assert respx_mock.calls.call_count == 1
    respx_mock.get(GEO).mock(
        return_value=httpx.Response(200, json={"results": [{"latitude": 48.85, "longitude": 2.35}]})
    )
    fixed = (await call(app, "PATCH", f"/trips/{trip['id']}", json={"destination": "Paris"})).json()
    assert (fixed["lat"], fixed["geo"]) == (48.85, "found")


async def test_weather_endpoint(app: FastAPI, respx_mock: respx.MockRouter) -> None:
    trips_weather.CACHE.clear()
    respx_mock.get(GEO).mock(
        return_value=httpx.Response(
            200, json={"results": [{"latitude": 52.52, "longitude": 13.41}]}
        )
    )
    trip = (await call(app, "POST", "/trips", json={**TRIP, "end_date": "2027-03-20"})).json()
    respx_mock.get(FORECAST).mock(
        return_value=httpx.Response(
            200,
            json={
                "daily": {
                    "time": ["2027-03-12", "2027-03-13", "2027-03-14", "2027-03-15"],
                    "temperature_2m_min": [1, 2, 3, 4],
                    "temperature_2m_max": [8, 9, 10, 11],
                    "precipitation_sum": [0, 0, 1, 2],
                    "weather_code": [1, 2, 3, 4],
                }
            },
        )
    )
    resp = await call(app, "GET", f"/trips/{trip['id']}/weather")
    assert resp.status_code == 200
    days = resp.json()["days"]
    assert [d["available"] for d in days] == [
        True,
        True,
        True,
        True,
        False,
        False,
        False,
        False,
        False,
    ]
    assert days[0]["day"] == "2027-03-12" and days[0]["temp_max"] == 8
    assert days[-1]["temp_max"] is None


async def test_weather_without_coordinates_is_409_and_unknown_trip_404(
    app: FastAPI, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(GEO).mock(return_value=httpx.Response(503))
    trip = (await call(app, "POST", "/trips", json=TRIP)).json()
    assert (await call(app, "GET", f"/trips/{trip['id']}/weather")).status_code == 409
    assert (await call(app, "GET", "/trips/999/weather")).status_code == 404


async def test_weather_forecast_failure_is_502(app: FastAPI, respx_mock: respx.MockRouter) -> None:
    trips_weather.CACHE.clear()
    respx_mock.get(GEO).mock(
        return_value=httpx.Response(
            200, json={"results": [{"latitude": 52.52, "longitude": 13.41}]}
        )
    )
    trip = (await call(app, "POST", "/trips", json=TRIP)).json()
    respx_mock.get(FORECAST).mock(return_value=httpx.Response(500))
    resp = await call(app, "GET", f"/trips/{trip['id']}/weather")
    assert resp.status_code == 502


async def test_trip_list_carries_the_packing_progress(app: FastAPI) -> None:
    trip = (await call(app, "POST", "/trips", json=TRIP)).json()
    assert (trip["packed"], trip["pack_total"]) == (0, len(DEFAULT_PACKING))
    pack = (await call(app, "GET", f"/trips/{trip['id']}")).json()["pack"]
    for item in pack[:3]:
        await call(app, "PATCH", f"/trips/{trip['id']}/pack/{item['id']}", json={"packed": True})
    listed = (await call(app, "GET", "/trips")).json()
    assert (listed[0]["packed"], listed[0]["pack_total"]) == (3, len(DEFAULT_PACKING))
    body = {**TRIP, "name": "Bare", "template": False}
    bare = (await call(app, "POST", "/trips", json=body)).json()
    assert (bare["packed"], bare["pack_total"]) == (0, 0)
