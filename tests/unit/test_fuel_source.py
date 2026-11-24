from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from homeserver.sources.fuel.client import FUEL_URL, FuelFetchError, FuelPrice, fetch_price
from homeserver.sources.fuel.source import FuelSource


def station(
    number: int, city: str, price: float | None, street: str = "Ny Kærvej"
) -> dict[str, Any]:
    prices = [{"product_name": "Svovlfri Diesel", "price": 17.39}]
    if price is not None:
        prices.insert(0, {"product_name": "Blyfri 95", "price": price})
    return {
        "facility_number": number,
        "street": street,
        "house_number": "1",
        "postal_code": 9000,
        "city": city,
        "last_updated_time": "2026-11-24T18:18:30.2833037+01:00",
        "prices": prices,
    }


FEED = {"items": [station(1034, "Haderslev", 15.79), station(394, "Aalborg", 15.89)]}


async def test_fetch_price_picks_the_configured_station_and_blyfri_95() -> None:
    with respx.mock:
        respx.get(FUEL_URL).respond(json=FEED)
        async with httpx.AsyncClient() as client:
            price = await fetch_price(client, 394)

    assert price == FuelPrice(
        station_id=394,
        label="Ny Kærvej, Aalborg",
        dkk_per_liter=15.89,
        updated_at=datetime(2026, 11, 24, 17, 18, 30, 283303, tzinfo=UTC),
    )


async def test_fetch_price_unknown_station_is_an_error() -> None:
    with respx.mock:
        respx.get(FUEL_URL).respond(json=FEED)
        async with httpx.AsyncClient() as client:
            with pytest.raises(FuelFetchError, match="station 999"):
                await fetch_price(client, 999)


async def test_fetch_price_station_without_blyfri_95_is_an_error() -> None:
    with respx.mock:
        respx.get(FUEL_URL).respond(json={"items": [station(394, "Aalborg", None)]})
        async with httpx.AsyncClient() as client:
            with pytest.raises(FuelFetchError, match="Blyfri 95"):
                await fetch_price(client, 394)


@pytest.mark.parametrize(
    "response",
    [httpx.Response(500), httpx.Response(200, text="<html>"), httpx.Response(200, json={"x": 1})],
)
async def test_fetch_price_bad_responses_raise_fetch_error(response: httpx.Response) -> None:
    with respx.mock:
        respx.get(FUEL_URL).mock(return_value=response)
        async with httpx.AsyncClient() as client:
            with pytest.raises(FuelFetchError):
                await fetch_price(client, 394)


async def test_source_stores_one_record_per_home_day_so_a_refetch_overwrites() -> None:
    tz = ZoneInfo("Europe/Copenhagen")
    source = FuelSource(394, tz, interval_minutes=360, max_age_minutes=1440)
    with respx.mock:
        respx.get(FUEL_URL).respond(json=FEED)
        records = await source.fetch()

    assert len(records) == 1
    record = records[0]
    assert (record.source, record.kind) == ("fuel", "petrol_price")
    assert record.external_id == f"394-{record.observed_at.astimezone(tz).date()}"
    assert record.payload == {
        "station_id": 394,
        "label": "Ny Kærvej, Aalborg",
        "dkk_per_liter": 15.89,
    }
