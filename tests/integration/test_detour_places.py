from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx
from sqlalchemy.orm import Session

from homeserver.sources.detour.geocode import NOMINATIM_URL, GeocodeError, ensure_place
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 23, 8, 0, tzinfo=UTC)
HIT = [{"lat": "56.1629", "lon": "10.2039", "display_name": "Netto, Aarhus"}]


async def _no_sleep(_: float) -> None:
    return None


@pytest.fixture
def repo(session: Session) -> Repository:
    return Repository(session)


@respx.mock
async def test_new_payee_is_geocoded_exactly_once(repo: Repository) -> None:
    route = respx.get(NOMINATIM_URL).mock(return_value=httpx.Response(200, json=HIT))
    clock = FixedClock(NOW)
    async with httpx.AsyncClient() as client:
        first = await ensure_place(repo, client, clock, "NETTO 1234 AARHUS", "ynab", _no_sleep)
        again = await ensure_place(repo, client, clock, "Netto 55", "ynab", _no_sleep)
    assert route.call_count == 1
    assert first is not None and again is not None
    assert (first.norm_name, first.lat, first.lon) == ("netto", 56.1629, 10.2039)
    assert again.id == first.id
    request = route.calls[0].request
    assert request.url.params["countrycodes"] == "dk"
    assert request.url.params["format"] == "jsonv2"
    assert request.url.params["limit"] == "1"
    assert "@" not in request.headers["user-agent"]


@respx.mock
async def test_miss_is_cached_for_30_days(repo: Repository) -> None:
    route = respx.get(NOMINATIM_URL).mock(return_value=httpx.Response(200, json=[]))
    clock = FixedClock(NOW)
    async with httpx.AsyncClient() as client:
        assert await ensure_place(repo, client, clock, "Nowhere", "task", _no_sleep) is None
        clock.advance(timedelta(days=29))
        assert await ensure_place(repo, client, clock, "Nowhere", "task", _no_sleep) is None
        assert route.call_count == 1
        clock.advance(timedelta(days=2))
        assert await ensure_place(repo, client, clock, "Nowhere", "task", _no_sleep) is None
    assert route.call_count == 2


@respx.mock
async def test_http_error_raises_and_is_not_cached(repo: Repository) -> None:
    route = respx.get(NOMINATIM_URL).mock(return_value=httpx.Response(503))
    async with httpx.AsyncClient() as client:
        with pytest.raises(GeocodeError):
            await ensure_place(repo, client, FixedClock(NOW), "Bilka", "ynab", _no_sleep)
        route.mock(return_value=httpx.Response(200, json=HIT))
        place = await ensure_place(repo, client, FixedClock(NOW), "Bilka", "ynab", _no_sleep)
    assert place is not None and place.lat == 56.1629


@respx.mock
async def test_known_names_lists_only_found_places(repo: Repository) -> None:
    respx.get(NOMINATIM_URL).mock(
        side_effect=[httpx.Response(200, json=HIT), httpx.Response(200, json=[])]
    )
    async with httpx.AsyncClient() as client:
        await ensure_place(repo, client, FixedClock(NOW), "Netto", "ynab", _no_sleep)
        await ensure_place(repo, client, FixedClock(NOW), "Nowhere", "ynab", _no_sleep)
    assert repo.known_place_names() == {"netto"}
