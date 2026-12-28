from datetime import UTC, date, datetime
from typing import Any

import httpx
import pytest
import respx

from homeserver.sources.nature.client import (
    GBIF_URL,
    SPECIES_URL,
    NatureFetchError,
    bounding_box,
    fetch_danish_name,
    fetch_occurrences,
)
from homeserver.sources.nature.source import NatureSource

LAT, LON = 57.05, 9.92
NAMES_RE = r"https://api\.gbif\.org/v1/species/\d+/vernacularNames"


def occ(key: int, species: str | None, lat: float, lon: float, day: str) -> dict[str, Any]:
    return {
        "key": key,
        "species": species,
        "speciesKey": hash(species) % 100000 if species else None,
        "decimalLatitude": lat,
        "decimalLongitude": lon,
        "eventDate": f"{day}T10:00:00",
    }


def page(results: list[dict[str, Any]], offset: int, end: bool) -> dict[str, Any]:
    return {"offset": offset, "limit": 300, "endOfRecords": end, "results": results}


def test_bounding_box_scales_longitude_by_latitude() -> None:
    south, north, west, east = bounding_box(LAT, LON, 10)
    assert north - LAT == pytest.approx(10 / 111.32, rel=1e-3)
    assert LAT - south == pytest.approx(north - LAT)
    assert east - LON > north - LAT  # degrees of longitude are shorter than degrees of latitude
    assert LON - west == pytest.approx(east - LON)


async def test_fetch_sends_filters_and_follows_pages() -> None:
    with respx.mock:
        route = respx.get(GBIF_URL).mock(
            side_effect=[
                httpx.Response(
                    200, json=page([occ(1, "Grus grus", LAT, LON, "2026-11-20")], 0, False)
                ),
                httpx.Response(
                    200, json=page([occ(2, "Grus grus", LAT, LON, "2026-11-21")], 1, True)
                ),
            ]
        )
        async with httpx.AsyncClient() as client:
            found = await fetch_occurrences(
                client, LAT, LON, 10, date(2026, 11, 16), date(2026, 11, 30), page_size=1
            )

    assert [o.key for o in found] == [1, 2]
    first, second = (c.request.url.params for c in route.calls)
    assert first["classKey"] == "212"
    assert first["eventDate"] == "2026-11-16,2026-11-30"
    assert first["decimalLatitude"].count(",") == 1
    assert first["decimalLongitude"].count(",") == 1
    assert first["limit"] == "1"
    assert (first["offset"], second["offset"]) == ("0", "1")


async def test_fetch_skips_records_without_species_or_coordinates_and_dedupes_keys() -> None:
    bad_coords = occ(3, "Grus grus", LAT, LON, "2026-11-20") | {"decimalLatitude": None}
    results = [
        occ(1, "Grus grus", LAT, LON, "2026-11-20"),
        occ(1, "Grus grus", LAT, LON, "2026-11-20"),
        occ(2, None, LAT, LON, "2026-11-20"),
        bad_coords,
    ]
    with respx.mock:
        respx.get(GBIF_URL).respond(json=page(results, 0, True))
        async with httpx.AsyncClient() as client:
            found = await fetch_occurrences(
                client, LAT, LON, 10, date(2026, 11, 16), date(2026, 11, 30)
            )
    assert [o.key for o in found] == [1]


@pytest.mark.parametrize(
    "response",
    [httpx.Response(503), httpx.Response(200, text="<html>"), httpx.Response(200, json={"x": 1})],
)
async def test_bad_responses_raise_fetch_error(response: httpx.Response) -> None:
    with respx.mock:
        respx.get(GBIF_URL).mock(return_value=response)
        async with httpx.AsyncClient() as client:
            with pytest.raises(NatureFetchError):
                await fetch_occurrences(
                    client, LAT, LON, 10, date(2026, 11, 16), date(2026, 11, 30)
                )


async def test_timeout_raises_fetch_error() -> None:
    with respx.mock:
        respx.get(GBIF_URL).mock(side_effect=httpx.ConnectTimeout("slow"))
        async with httpx.AsyncClient() as client:
            with pytest.raises(NatureFetchError):
                await fetch_occurrences(
                    client, LAT, LON, 10, date(2026, 11, 16), date(2026, 11, 30)
                )


def make_source() -> NatureSource:
    return NatureSource(
        LAT,
        LON,
        10,
        interval_minutes=1440,
        max_age_minutes=2880,
        now=lambda: datetime(2026, 11, 30, 12, tzinfo=UTC),
    )


RESULTS = [
    occ(1, "Grus grus", LAT + 0.05, LON, "2026-11-20"),  # week 47, ~5.5 km
    occ(2, "Grus grus", LAT + 0.02, LON, "2026-11-21"),  # week 47, ~2.2 km
    occ(3, "Grus grus", LAT, LON, "2026-11-25"),  # week 48
    occ(4, "Buteo lagopus", LAT, LON + 0.01, "2026-11-25"),  # week 48
]


async def test_source_writes_one_record_per_species_per_iso_week() -> None:
    with respx.mock:
        route = respx.get(GBIF_URL).respond(json=page(RESULTS, 0, True))
        respx.get(url__regex=NAMES_RE).respond(json={"results": []})
        records = await make_source().fetch()

    # The window starts on a Monday so every week in it is complete: 14 days back is 16 Nov,
    # which is already the Monday of ISO week 47.
    assert route.calls[0].request.url.params["eventDate"] == "2026-11-16,2026-11-30"
    by_id = {r.external_id: r for r in records}
    assert len(records) == len(by_id) == 3
    assert {(r.source, r.kind) for r in records} == {("nature", "species_week")}
    crane = next(
        r
        for r in records
        if r.payload["species"] == "Grus grus" and r.payload["week"] == "2026-W47"
    )
    assert crane.payload["count"] == 2
    assert crane.payload["nearest_km"] == pytest.approx(2.2, abs=0.1)
    assert crane.observed_at == datetime(2026, 11, 16, tzinfo=UTC)


async def test_window_start_snaps_back_to_monday() -> None:
    source = NatureSource(
        LAT, LON, 10, 1440, 2880, now=lambda: datetime(2026, 12, 2, 12, tzinfo=UTC)
    )
    with respx.mock:
        route = respx.get(GBIF_URL).respond(json=page([], 0, True))
        await source.fetch()
    # 14 days before Wed 2 Dec is Wed 18 Nov, whose week starts Mon 16 Nov.
    assert route.calls[0].request.url.params["eventDate"] == "2026-11-16,2026-12-02"


async def test_rerun_yields_identical_ids_and_counts() -> None:
    with respx.mock:
        respx.get(GBIF_URL).respond(json=page(RESULTS, 0, True))
        respx.get(url__regex=NAMES_RE).respond(json={"results": []})
        first = await make_source().fetch()
        second = await make_source().fetch()
    assert first == second


async def test_failed_call_raises_so_stored_records_stay() -> None:
    with respx.mock:
        respx.get(GBIF_URL).respond(503)
        with pytest.raises(NatureFetchError):
            await make_source().fetch()


def names(*pairs: tuple[str, str]) -> dict[str, object]:
    return {"results": [{"vernacularName": n, "language": lang} for n, lang in pairs]}


async def test_danish_name_is_the_dan_vernacular_name() -> None:
    with respx.mock:
        route = respx.get(f"{SPECIES_URL}/7/vernacularNames").respond(
            json=names(("Common Crane", "eng"), ("Trane", "dan"), ("Kranich", "deu"))
        )
        async with httpx.AsyncClient() as client:
            assert await fetch_danish_name(client, 7) == "Trane"
    assert route.called


async def test_danish_name_is_none_without_dan_entry_or_on_failure() -> None:
    with respx.mock:
        respx.get(f"{SPECIES_URL}/7/vernacularNames").respond(json=names(("Crane", "eng")))
        respx.get(f"{SPECIES_URL}/8/vernacularNames").respond(503)
        async with httpx.AsyncClient() as client:
            assert await fetch_danish_name(client, 7) is None
            assert await fetch_danish_name(client, 8) is None


async def test_source_stores_danish_name_and_looks_up_each_species_once() -> None:
    with respx.mock:
        respx.get(GBIF_URL).respond(json=page(RESULTS, 0, True))
        crane_key = RESULTS[0]["speciesKey"]
        crane = respx.get(f"{SPECIES_URL}/{crane_key}/vernacularNames").respond(
            json=names(("Trane", "dan"))
        )
        respx.get(url__regex=NAMES_RE).respond(json=names(("Rough-legged Buzzard", "eng")))
        records = await make_source().fetch()
    assert crane.call_count == 1
    by_species = {r.payload["species"]: r.payload for r in records}
    assert {r.payload.get("name_da") for r in records if r.payload["species"] == "Grus grus"} == {
        "Trane"
    }
    assert "name_da" not in by_species["Buteo lagopus"]
