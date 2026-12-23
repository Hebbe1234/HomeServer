import json
from datetime import datetime
from pathlib import Path

import httpx
import pytest
import respx

from homeserver.sources.commute.client import CommuteFetchError
from homeserver.sources.detour.rule import (
    DETOUR_AFTER_HOUR,
    Detour,
    Place,
    detour_rule,
    fetch_detour,
    group_places,
)

KEY = "sekrit-key-123"
ORIGIN = "57.0488,9.9217"
DEST = "57.1234,10.0456"
WAYPOINT = "57.0800,9.9800"
DIRECT_URL = f"https://api.tomtom.com/routing/1/calculateRoute/{ORIGIN}:{DEST}/json"
VIA_URL = f"https://api.tomtom.com/routing/1/calculateRoute/{ORIGIN}:{WAYPOINT}:{DEST}/json"
DIRECT = json.loads(Path("tests/fixtures/commute/route.json").read_text())
VIA = json.loads(Path("tests/fixtures/commute/route_waypoint.json").read_text())


async def _fetch() -> Detour:
    async with httpx.AsyncClient() as client:
        return await fetch_detour(client, KEY, ORIGIN, DEST, WAYPOINT)


async def test_extra_time_and_distance_versus_direct_route() -> None:
    with respx.mock:
        direct = respx.get(DIRECT_URL).respond(json=DIRECT)
        via = respx.get(VIA_URL).respond(json=VIA)
        result = await _fetch()
    assert result == Detour(extra_seconds=180, extra_metres=1500)
    assert direct.call_count == 1 and via.call_count == 1
    assert via.calls.last.request.url.params["key"] == KEY


@pytest.mark.parametrize("status", [403, 429, 500])
async def test_http_error_hides_secrets(status: int) -> None:
    with respx.mock:
        respx.get(DIRECT_URL).respond(json=DIRECT)
        respx.get(VIA_URL).respond(status)
        with pytest.raises(CommuteFetchError) as info:
            await _fetch()
    assert str(status) in str(info.value)
    assert KEY not in str(info.value)
    assert "57.08" not in str(info.value)


@pytest.mark.parametrize("body", [{}, {"routes": []}, {"routes": [{"summary": {}}]}, []])
async def test_malformed_body(body: object) -> None:
    with respx.mock:
        respx.get(DIRECT_URL).respond(json=DIRECT)
        respx.get(VIA_URL).respond(json=body)
        with pytest.raises(CommuteFetchError):
            await _fetch()


async def test_negative_difference_is_clamped_to_zero() -> None:
    with respx.mock:
        respx.get(DIRECT_URL).respond(json=VIA)
        respx.get(VIA_URL).respond(json=DIRECT)
        result = await _fetch()
    assert result == Detour(extra_seconds=0, extra_metres=0)


def _at(hour: int, minute: int = 0, day: int = 23) -> datetime:
    return datetime(2026, 12, day, hour, minute)  # 2026-12-23 is a Wednesday


def test_after_hour_constant() -> None:
    assert DETOUR_AFTER_HOUR == 15


@pytest.mark.parametrize(
    ("extra", "work_day", "now", "expected"),
    [
        (360, True, _at(15, 0), True),  # exactly at the threshold and at 15:00
        (361, True, _at(15, 0), False),  # one second over
        (60, True, _at(14, 59), False),  # before 15:00
        (60, False, _at(16), False),  # not a commute work day
        (0, True, _at(23, 59), True),
    ],
)
def test_detour_rule(extra: int, work_day: bool, now: datetime, expected: bool) -> None:
    assert detour_rule(extra, work_day, now, threshold_minutes=6) is expected


def test_group_places_merges_close_coordinates() -> None:
    netto = Place("netto", 57.0500, 9.9200)
    matas = Place("matas", 57.0508, 9.9200)  # ~89 m from netto
    far = Place("apotek", 57.0600, 9.9200)  # ~1.1 km
    groups = group_places([netto, far, matas])
    assert [[p.name for p in g] for g in groups] == [["netto", "matas"], ["apotek"]]


def test_group_places_just_over_radius_stays_apart() -> None:
    a = Place("a", 57.0, 10.0)
    b = Place("b", 57.0017, 10.0)  # ~189 m
    assert len(group_places([a, b])) == 2
    assert group_places([]) == []
