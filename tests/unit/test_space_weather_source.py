from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import respx

from homeserver.sources.space_weather.client import (
    KP_URL,
    KpSlot,
    SpaceWeatherFetchError,
    fetch_kp,
    parse_kp,
)
from homeserver.sources.space_weather.source import SpaceWeatherSource

LISTS: list[Any] = [
    ["time_tag", "kp", "observed", "noaa_scale"],
    ["2026-11-30 00:00:00", "2.33", "observed", None],
    ["2026-11-30 03:00:00", "4.67", "estimated", "G1"],
    ["2026-11-30 06:00:00", "5.00", "predicted", "G1"],
]
OBJECTS: list[Any] = [
    {"time_tag": "2026-11-30T00:00:00", "kp": 2.33, "observed": "observed", "noaa_scale": None},
    {"time_tag": "2026-11-30T03:00:00", "kp": 4.67, "observed": "estimated", "noaa_scale": "G1"},
    {"time_tag": "2026-11-30T06:00:00", "kp": 5, "observed": "predicted", "noaa_scale": "G1"},
]
EXPECTED = [
    KpSlot(datetime(2026, 11, 30, 0, tzinfo=UTC), 2.33, "observed", None),
    KpSlot(datetime(2026, 11, 30, 3, tzinfo=UTC), 4.67, "estimated", "G1"),
    KpSlot(datetime(2026, 11, 30, 6, tzinfo=UTC), 5.0, "predicted", "G1"),
]


def test_both_layouts_parse_into_identical_slots() -> None:
    assert parse_kp(LISTS) == EXPECTED
    assert parse_kp(OBJECTS) == EXPECTED


@pytest.mark.parametrize(
    "body",
    [
        [],
        {"x": 1},
        "text",
        [["time_tag", "kp", "observed"]],
        [["time_tag", "kp", "observed"], ["not a time", "1", "observed"]],
        [{"time_tag": "2026-11-30T00:00:00", "kp": "abc", "observed": "observed"}],
        [{"time_tag": "2026-11-30T00:00:00", "kp": 12, "observed": "observed"}],
        [{"time_tag": "2026-11-30T00:00:00", "kp": 3, "observed": "weird"}],
        [{"kp": 3, "observed": "observed"}],
        [["x"], ["y"]],
    ],
)
def test_malformed_or_empty_payload_raises(body: object) -> None:
    with pytest.raises(SpaceWeatherFetchError):
        parse_kp(body)


async def test_fetch_kp_reads_the_feed() -> None:
    with respx.mock:
        respx.get(KP_URL).respond(json=LISTS)
        async with httpx.AsyncClient() as client:
            assert await fetch_kp(client) == EXPECTED


@pytest.mark.parametrize(
    "response",
    [httpx.Response(500), httpx.Response(200, text="<html>"), httpx.Response(200, json=[])],
)
async def test_fetch_kp_bad_responses_raise(response: httpx.Response) -> None:
    with respx.mock:
        respx.get(KP_URL).mock(return_value=response)
        async with httpx.AsyncClient() as client:
            with pytest.raises(SpaceWeatherFetchError):
                await fetch_kp(client)


async def test_source_makes_one_record_per_slot() -> None:
    source = SpaceWeatherSource(interval_minutes=180, max_age_minutes=540)
    with respx.mock:
        respx.get(KP_URL).respond(json=OBJECTS)
        records = await source.fetch()

    assert [r.kind for r in records] == ["kp"] * 3
    assert records[1].external_id == "2026-11-30T03:00:00+00:00"
    assert records[1].observed_at == datetime(2026, 11, 30, 3, tzinfo=UTC)
    assert records[1].payload == {"kp": 4.67, "status": "estimated", "noaa_scale": "G1"}
    assert records[0].payload["noaa_scale"] is None


async def test_source_error_on_bad_feed() -> None:
    source = SpaceWeatherSource(interval_minutes=180, max_age_minutes=540)
    with respx.mock:
        respx.get(KP_URL).respond(json=[])
        with pytest.raises(SpaceWeatherFetchError):
            await source.fetch()
