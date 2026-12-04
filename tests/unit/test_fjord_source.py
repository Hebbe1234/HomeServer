import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from homeserver.sources.fjord.client import (
    OBSERVATION_URL,
    USER_AGENT,
    FjordFetchError,
    FjordObservation,
    fetch_station,
    parse_observations,
    parse_stations,
)
from homeserver.sources.fjord.source import FjordSource

FIXTURES = Path(__file__).parent.parent / "fixtures" / "fjord"
NOW = datetime(2026, 12, 4, 13, 5, tzinfo=UTC)
MAX_AGE = timedelta(minutes=120)


def load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text())


def test_parse_keeps_wanted_parameters_and_drops_old_values() -> None:
    got = parse_observations(
        load("observations_logstor.json"), {"sea_reg", "tw"}, now=NOW, max_age=MAX_AGE
    )
    assert got == [
        FjordObservation("20423", "sea_reg", -3.0, datetime(2026, 12, 4, 13, 0, tzinfo=UTC)),
        FjordObservation("20423", "tw", 5.2, datetime(2026, 12, 4, 12, 50, tzinfo=UTC)),
    ]


def test_parse_only_the_asked_parameters() -> None:
    got = parse_observations(
        load("observations_logstor.json"), {"sea_reg"}, now=NOW, max_age=MAX_AGE
    )
    assert [o.parameter for o in got] == ["sea_reg"]


def test_empty_and_stale_station_gives_nothing() -> None:
    assert (
        parse_observations(load("observations_empty.json"), {"sea_reg"}, now=NOW, max_age=MAX_AGE)
        == []
    )
    later = NOW + timedelta(hours=5)
    assert (
        parse_observations(
            load("observations_aalborg.json"), {"sea_reg"}, now=later, max_age=MAX_AGE
        )
        == []
    )


@pytest.mark.parametrize(
    "body",
    [
        [],
        "text",
        {"features": "x"},
        {"features": [1]},
        {"features": [{"properties": {}}]},
        load("observations_malformed.json"),
        {
            "features": [
                {
                    "properties": {
                        "parameterId": "sea_reg",
                        "value": 1,
                        "observed": "x",
                        "stationId": "1",
                    }
                }
            ]
        },
    ],
)
def test_malformed_payload_raises(body: object) -> None:
    with pytest.raises(FjordFetchError):
        parse_observations(body, {"sea_reg"}, now=NOW, max_age=MAX_AGE)


def test_parse_stations() -> None:
    assert parse_stations("20302:sea_reg, 20423:sea_reg+tw") == {
        "20302": ("sea_reg",),
        "20423": ("sea_reg", "tw"),
    }
    with pytest.raises(ValueError):
        parse_stations("20302")


async def test_fetch_station_one_request_with_honest_user_agent() -> None:
    with respx.mock:
        route = respx.get(OBSERVATION_URL).respond(json=load("observations_logstor.json"))
        async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}) as client:
            got = await fetch_station(client, "20423", ("sea_reg", "tw"), now=NOW, max_age=MAX_AGE)
    assert route.call_count == 1
    request = route.calls[0].request
    assert request.url.params["stationId"] == "20423"
    assert "HomeServer" in request.headers["user-agent"]
    assert len(got) == 2


@pytest.mark.parametrize(
    "response",
    [httpx.Response(500), httpx.Response(200, text="<html>"), httpx.Response(200, json=[])],
)
async def test_fetch_station_bad_responses_raise(response: httpx.Response) -> None:
    with respx.mock:
        respx.get(OBSERVATION_URL).mock(return_value=response)
        async with httpx.AsyncClient() as client:
            with pytest.raises(FjordFetchError):
                await fetch_station(client, "20302", ("sea_reg",), now=NOW, max_age=MAX_AGE)


def make_source() -> FjordSource:
    return FjordSource(
        stations={"20302": ("sea_reg",), "20423": ("sea_reg", "tw")},
        interval_minutes=10,
        max_age_minutes=30,
        value_max_age_minutes=120,
        clock=lambda: NOW,
    )


async def test_source_maps_observations_to_idempotent_records() -> None:
    source = make_source()
    with respx.mock:
        respx.get(OBSERVATION_URL, params={"stationId": "20302"}).respond(
            json=load("observations_aalborg.json")
        )
        route = respx.get(OBSERVATION_URL, params={"stationId": "20423"}).respond(
            json=load("observations_logstor.json")
        )
        first = await source.fetch()
        second = await source.fetch()
    assert route.call_count == 2
    assert len(first) == 4
    assert [r.external_id for r in first] == [r.external_id for r in second]
    rec = first[0]
    assert rec.source == "fjord" and rec.kind == "observation"
    assert rec.external_id == "20302:sea_reg:2026-12-04T13:00:00+00:00"
    assert rec.observed_at == datetime(2026, 12, 4, 13, tzinfo=UTC)
    assert rec.payload == {"station": "20302", "parameter": "sea_reg", "value": -4.0}


async def test_source_skips_station_without_recent_value() -> None:
    source = make_source()
    with respx.mock:
        respx.get(OBSERVATION_URL, params={"stationId": "20302"}).respond(
            json=load("observations_empty.json")
        )
        respx.get(OBSERVATION_URL, params={"stationId": "20423"}).respond(
            json=load("observations_logstor.json")
        )
        records = await source.fetch()
    assert {r.payload["station"] for r in records} == {"20423"}


async def test_failed_station_fails_the_whole_fetch() -> None:
    source = make_source()
    with respx.mock:
        respx.get(OBSERVATION_URL, params={"stationId": "20302"}).respond(
            json=load("observations_aalborg.json")
        )
        respx.get(OBSERVATION_URL, params={"stationId": "20423"}).respond(503)
        with pytest.raises(FjordFetchError):
            await source.fetch()
