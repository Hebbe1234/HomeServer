from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
import respx

from homeserver.sources.meter.client import (
    BASE_URL,
    MeterAuthError,
    MeterClient,
    MeterFetchError,
    MeterPartialDayError,
    MeterRateLimitError,
    parse_charges,
    parse_time_series,
)

MP = "571313100000000001"


def _points(n: int, first: float = 0.1, quality: str = "A01") -> list[dict[str, str]]:
    return [
        {
            "position": str(i + 1),
            "out_Quantity.quantity": str(round(first + i / 100, 3)),
            "out_Quantity.quality": quality,
        }
        for i in range(n)
    ]


def _period(start: str, n: int, **kw: Any) -> dict[str, Any]:
    return {
        "resolution": "PT1H",
        "timeInterval": {"start": start, "end": start},
        "Point": _points(n, **kw),
    }


def _series(*periods: dict[str, Any]) -> dict[str, Any]:
    return {
        "result": [{"MyEnergyData_MarketDocument": {"TimeSeries": [{"Period": list(periods)}]}}]
    }


def test_parse_time_series_maps_periods_to_local_days() -> None:
    body = _series(
        _period("2026-03-01T23:00:00Z", 24),  # local 2026-03-02
        _period("2026-03-02T23:00:00Z", 24, first=1.0, quality="A02"),
    )
    days = parse_time_series(body)
    assert [d.day for d in days] == [date(2026, 3, 2), date(2026, 3, 3)]
    assert len(days[0].kwh) == 24
    assert days[0].kwh[0] == 0.1
    assert days[1].kwh[0] == 1.0
    assert days[0].quality == ["A01"] * 24
    assert days[1].quality == ["A02"] * 24


def test_parse_time_series_dst_days_have_23_and_25_hours() -> None:
    body = _series(
        _period("2026-03-28T23:00:00Z", 23),  # local 2026-03-29, spring forward
        _period("2026-10-24T22:00:00Z", 25),  # local 2026-10-25, fall back
    )
    days = parse_time_series(body)
    assert [len(d.kwh) for d in days] == [23, 25]


def test_parse_time_series_partial_day_raises() -> None:
    body = _series(_period("2026-03-01T23:00:00Z", 10))
    with pytest.raises(MeterPartialDayError) as exc:
        parse_time_series(body)
    assert exc.value.day == date(2026, 3, 2)


def test_parse_time_series_tolerates_missing_fields() -> None:
    assert parse_time_series({"result": []}) == []
    assert parse_time_series({"result": [{"MyEnergyData_MarketDocument": {}}]}) == []
    assert parse_time_series(_series({"timeInterval": {}, "Point": []})) == []
    # A point without a quality flag still counts; the quality is then empty.
    body = _series(_period("2026-03-01T23:00:00Z", 24))
    for p in body["result"][0]["MyEnergyData_MarketDocument"]["TimeSeries"][0]["Period"][0][
        "Point"
    ]:
        del p["out_Quantity.quality"]
    assert parse_time_series(body)[0].quality == [""] * 24


def test_parse_time_series_garbage_raises() -> None:
    with pytest.raises(MeterFetchError):
        parse_time_series(["nope"])


def test_parse_time_series_merges_duplicate_periods_for_a_day() -> None:
    body = _series(_period("2026-03-01T23:00:00Z", 24), _period("2026-03-01T23:00:00Z", 24))
    assert len(parse_time_series(body)) == 1


CHARGES = {
    "result": [
        {
            "result": {
                "tariffs": [
                    {
                        "name": "Nettarif C",
                        "description": "Transmissions nettarif",
                        "prices": [
                            {"position": "1", "price": 0.1},
                            {"position": "2", "price": 0.2},
                        ],
                    },
                    {"name": "Flat", "price": 0.05},
                ],
                "subscriptions": [{"name": "Abonnement", "price": 49.0}],
                "fees": [{"name": "Elafgift", "price": 0.008}],
            }
        }
    ]
}


def test_parse_charges() -> None:
    c = parse_charges(CHARGES)
    assert [(t.name, t.hourly) for t in c.tariffs] == [
        ("Nettarif C", [0.1, 0.2]),
        ("Flat", [0.05]),
    ]
    assert [(s.name, s.dkk) for s in c.subscriptions] == [("Abonnement", 49.0)]
    assert [(f.name, f.dkk) for f in c.fees] == [("Elafgift", 0.008)]


def test_parse_charges_tolerates_missing_fields() -> None:
    c = parse_charges({"result": [{"result": {"tariffs": [{"price": "x"}, {}]}}]})
    assert c.tariffs == [] and c.subscriptions == [] and c.fees == []
    assert parse_charges({"result": []}).tariffs == []


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 3, 10, 12, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


async def _make(http: httpx.AsyncClient, clock: Clock | None = None) -> MeterClient:
    return MeterClient(http, "refresh-secret", MP, clock=clock or Clock())


async def test_token_exchange_and_caching() -> None:
    clock = Clock()
    with respx.mock:
        tok = respx.get(f"{BASE_URL}/api/Token").respond(json={"result": "access-1"})
        data = respx.post(url__startswith=f"{BASE_URL}/api/meterdata/gettimeseries/").respond(
            json=_series()
        )
        async with httpx.AsyncClient() as http:
            c = await _make(http, clock)
            await c.fetch_time_series(date(2026, 3, 1), date(2026, 3, 5))
            await c.fetch_time_series(date(2026, 3, 1), date(2026, 3, 5))
            assert tok.call_count == 1
            assert tok.calls.last.request.headers["authorization"] == "Bearer refresh-secret"
            assert data.calls.last.request.headers["authorization"] == "Bearer access-1"
            # Shortly before the 24 h expiry the token is exchanged again.
            clock.now += timedelta(hours=23, minutes=30)
            await c.fetch_time_series(date(2026, 3, 1), date(2026, 3, 5))
            assert tok.call_count == 2


async def test_time_series_request_shape_and_chunking() -> None:
    with respx.mock:
        respx.get(f"{BASE_URL}/api/Token").respond(json={"result": "a"})
        route = respx.post(url__startswith=f"{BASE_URL}/api/meterdata/gettimeseries/").respond(
            json=_series(_period("2026-03-01T23:00:00Z", 24))
        )
        async with httpx.AsyncClient() as http:
            c = await _make(http)
            await c.fetch_time_series(date(2026, 1, 1), date(2026, 1, 25), max_days=10)
    paths = [call.request.url.path for call in route.calls]
    assert paths == [
        "/CustomerApi/api/meterdata/gettimeseries/2026-01-01/2026-01-11/Hour",
        "/CustomerApi/api/meterdata/gettimeseries/2026-01-11/2026-01-21/Hour",
        "/CustomerApi/api/meterdata/gettimeseries/2026-01-21/2026-01-26/Hour",
    ]
    import json

    assert json.loads(route.calls[0].request.content) == {"meteringPoints": {"meteringPoint": [MP]}}


async def test_chunks_are_merged_and_sorted() -> None:
    with respx.mock:
        respx.get(f"{BASE_URL}/api/Token").respond(json={"result": "a"})
        respx.post(url__startswith=f"{BASE_URL}/api/meterdata/gettimeseries/").mock(
            side_effect=[
                httpx.Response(200, json=_series(_period("2026-01-11T23:00:00Z", 24))),
                httpx.Response(200, json=_series(_period("2026-01-01T23:00:00Z", 24))),
            ]
        )
        async with httpx.AsyncClient() as http:
            c = await _make(http)
            days = await c.fetch_time_series(date(2026, 1, 1), date(2026, 1, 15), max_days=10)
    assert [d.day for d in days] == [date(2026, 1, 2), date(2026, 1, 12)]


async def test_fetch_charges() -> None:
    with respx.mock:
        respx.get(f"{BASE_URL}/api/Token").respond(json={"result": "a"})
        route = respx.post(f"{BASE_URL}/api/meteringpoints/meteringpoint/getcharges").respond(
            json=CHARGES
        )
        async with httpx.AsyncClient() as http:
            c = await _make(http)
            charges = await c.fetch_charges()
    assert charges.fees[0].name == "Elafgift"
    assert b"571313100000000001" in route.calls.last.request.content


async def test_expired_token_is_a_typed_auth_error_without_leaking() -> None:
    with respx.mock:
        respx.get(f"{BASE_URL}/api/Token").respond(401)
        async with httpx.AsyncClient() as http:
            c = await _make(http)
            with pytest.raises(MeterAuthError) as exc:
                await c.fetch_charges()
    assert "refresh-secret" not in str(exc.value)


async def test_401_on_data_drops_the_cached_access_token() -> None:
    with respx.mock:
        tok = respx.get(f"{BASE_URL}/api/Token").respond(json={"result": "a"})
        respx.post(f"{BASE_URL}/api/meteringpoints/meteringpoint/getcharges").mock(
            side_effect=[httpx.Response(401), httpx.Response(200, json=CHARGES)]
        )
        async with httpx.AsyncClient() as http:
            c = await _make(http)
            with pytest.raises(MeterAuthError):
                await c.fetch_charges()
            await c.fetch_charges()
    assert tok.call_count == 2


async def test_429_is_a_rate_limit_error() -> None:
    with respx.mock:
        respx.get(f"{BASE_URL}/api/Token").respond(json={"result": "a"})
        respx.post(f"{BASE_URL}/api/meteringpoints/meteringpoint/getcharges").respond(429)
        async with httpx.AsyncClient() as http:
            c = await _make(http)
            with pytest.raises(MeterRateLimitError):
                await c.fetch_charges()


async def test_other_failures_are_fetch_errors() -> None:
    with respx.mock:
        respx.get(f"{BASE_URL}/api/Token").respond(500)
        async with httpx.AsyncClient() as http:
            c = await _make(http)
            with pytest.raises(MeterFetchError) as exc:
                await c.fetch_charges()
    assert not isinstance(exc.value, MeterAuthError)


async def test_token_response_without_result_is_a_fetch_error() -> None:
    with respx.mock:
        respx.get(f"{BASE_URL}/api/Token").respond(json={})
        async with httpx.AsyncClient() as http:
            c = await _make(http)
            with pytest.raises(MeterFetchError):
                await c.fetch_charges()
