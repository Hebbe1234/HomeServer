import logging
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

# OK's open price feed (no key): every OK station with its current prices, in DKK per litre.
# OK charges one price nationwide, so one station stands for "here".
FUEL_URL = "https://mobility-prices.ok.dk/api/v1/fuel-prices"
PRODUCT = "Blyfri 95"
TIMEOUT_SECONDS = 15.0

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class FuelFetchError(Exception):
    """The fuel price feed could not be reached or returned an unusable response."""


@dataclass(frozen=True)
class FuelPrice:
    station_id: int
    label: str  # "street, city"
    dkk_per_liter: float
    updated_at: datetime  # when the station last changed its prices, timezone-aware UTC


async def fetch_price(client: httpx.AsyncClient, station_id: int) -> FuelPrice:
    """The Blyfri 95 price at one OK station."""
    try:
        response = await client.get(FUEL_URL)
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPStatusError as exc:
        raise FuelFetchError(
            f"fuel price request failed: HTTP {exc.response.status_code}"
        ) from None
    except httpx.HTTPError as exc:
        raise FuelFetchError(f"fuel price request failed: {type(exc).__name__}") from None
    except ValueError as exc:
        raise FuelFetchError("fuel price feed returned a non-JSON body") from exc
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list):
        raise FuelFetchError("fuel price feed has no 'items' list")
    for item in items:
        if isinstance(item, dict) and item.get("facility_number") == station_id:
            return _parse(station_id, item)
    raise FuelFetchError(f"fuel price feed has no station {station_id}")


def _parse(station_id: int, item: dict[str, object]) -> FuelPrice:
    prices = item.get("prices")
    price = None
    for p in prices if isinstance(prices, list) else []:
        if isinstance(p, dict) and p.get("product_name") == PRODUCT:
            price = p.get("price")
            break
    if not isinstance(price, int | float) or isinstance(price, bool):
        raise FuelFetchError(f"station {station_id} has no {PRODUCT} price")
    try:
        updated = datetime.fromisoformat(str(item["last_updated_time"])).astimezone(UTC)
    except (KeyError, ValueError):
        raise FuelFetchError(f"station {station_id} has no usable update time") from None
    label = ", ".join(str(item[k]) for k in ("street", "city") if item.get(k))
    return FuelPrice(station_id, label, float(price), updated)
