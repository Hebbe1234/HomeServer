from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import respx

from homeserver.sources.electricity.client import (
    ElectricityFetchError,
    PricePoint,
    fetch_prices,
)
from homeserver.sources.electricity.source import ElectricitySource

URL = "https://api.energidataservice.dk/dataset/DayAheadPrices"
START = datetime(2026, 11, 24, 0, 0, tzinfo=UTC)
END = datetime(2026, 11, 26, 0, 0, tzinfo=UTC)


def _body(*rows: tuple[str, float]) -> dict[str, Any]:
    return {
        "total": len(rows),
        "dataset": "DayAheadPrices",
        "records": [
            {"TimeUTC": t, "PriceArea": "DK1", "DayAheadPriceDKK": p, "DayAheadPriceEUR": p / 7.5}
            for t, p in rows
        ],
    }


GOOD = _body(("2026-11-24T00:00:00", 500.0), ("2026-11-24T01:00:00", 1250.0))


async def test_fetch_prices_parses_and_converts_units() -> None:
    with respx.mock:
        route = respx.get(URL).respond(json=GOOD)
        async with httpx.AsyncClient() as client:
            points = await fetch_prices(client, "DK1", START, END)

    assert points == [
        PricePoint(datetime(2026, 11, 24, 0, 0, tzinfo=UTC), 0.5),
        PricePoint(datetime(2026, 11, 24, 1, 0, tzinfo=UTC), 1.25),
    ]
    assert points[0].hour_start.tzinfo is not None
    params = route.calls.last.request.url.params
    assert params["start"] == "2026-11-24T00:00"
    assert params["end"] == "2026-11-26T00:00"
    assert params["filter"] == '{"PriceArea": ["DK1"]}'
    assert params["sort"] == "TimeUTC asc"


async def test_fetch_prices_empty_is_not_an_error() -> None:
    with respx.mock:
        respx.get(URL).respond(json=_body())
        async with httpx.AsyncClient() as client:
            assert await fetch_prices(client, "DK1", START, END) == []


async def test_fetch_prices_raises_on_500() -> None:
    with respx.mock:
        respx.get(URL).respond(status_code=500)
        async with httpx.AsyncClient() as client:
            with pytest.raises(ElectricityFetchError, match="HTTP 500"):
                await fetch_prices(client, "DK1", START, END)


async def test_fetch_prices_raises_on_non_json() -> None:
    with respx.mock:
        respx.get(URL).respond(text="<html>nope</html>")
        async with httpx.AsyncClient() as client:
            with pytest.raises(ElectricityFetchError, match="non-JSON"):
                await fetch_prices(client, "DK1", START, END)


@pytest.mark.parametrize(
    "body",
    [
        [],
        {},
        {"records": "x"},
        {"records": [{"TimeUTC": "2026-11-24T00:00:00"}]},
        {"records": [{"TimeUTC": "garbage", "DayAheadPriceDKK": 1.0}]},
        {"records": [{"TimeUTC": "2026-11-24T00:00:00", "DayAheadPriceDKK": "abc"}]},
        {"records": ["x"]},
    ],
)
async def test_fetch_prices_raises_on_malformed_body(body: object) -> None:
    with respx.mock:
        respx.get(URL).respond(json=body)
        async with httpx.AsyncClient() as client:
            with pytest.raises(ElectricityFetchError):
                await fetch_prices(client, "DK1", START, END)


async def test_source_emits_one_record_per_point() -> None:
    with respx.mock:
        route = respx.get(URL).respond(json=GOOD)
        records = await ElectricitySource("DK1", 60, 180).fetch()

    assert route.called
    assert len(records) == 2
    first = records[0]
    assert first.source == "electricity"
    assert first.kind == "spot_price"
    assert first.external_id == "2026-11-24T00:00:00+00:00"
    assert first.observed_at == datetime(2026, 11, 24, 0, 0, tzinfo=UTC)
    assert first.observed_at.utcoffset() is not None
    assert first.payload == {"area": "DK1", "dkk_per_kwh": 0.5}


async def test_source_external_ids_are_stable_across_fetches() -> None:
    with respx.mock:
        respx.get(URL).respond(json=GOOD)
        src = ElectricitySource("DK1", 60, 180)
        a = await src.fetch()
        b = await src.fetch()
    assert [r.external_id for r in a] == [r.external_id for r in b]


def test_source_exposes_schedule() -> None:
    src = ElectricitySource("DK2", 60, 180)
    assert (src.name, src.interval_minutes, src.max_age_minutes) == ("electricity", 60, 180)


async def test_backfill_fetches_the_window_in_chunks() -> None:
    source = ElectricitySource("DK1", 60, 180)
    start = datetime(2026, 11, 10, 0, 0, tzinfo=UTC)
    end = datetime(2026, 11, 20, 0, 0, tzinfo=UTC)  # 10 days: two requests of at most 7
    with respx.mock:
        route = respx.get(URL).respond(json=GOOD)
        records = await source.backfill(start, end)

    assert route.call_count == 2
    assert route.calls[0].request.url.params["start"] == "2026-11-10T00:00"
    assert route.calls[0].request.url.params["end"] == "2026-11-17T00:00"
    assert route.calls[1].request.url.params["start"] == "2026-11-17T00:00"
    assert [r.kind for r in records] == ["spot_price"] * 4
    assert records[0].external_id == "2026-11-24T00:00:00+00:00"
