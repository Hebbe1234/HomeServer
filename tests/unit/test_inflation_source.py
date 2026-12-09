import json
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import respx

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.inflation.client import (
    ATTRIBUTION,
    DATA_URL,
    InflationFetchError,
    PricePoint,
    fetch_prices,
    parse_category_map,
    parse_jsonstat,
)
from homeserver.sources.inflation.source import InflationSource


def _body() -> dict[str, Any]:
    # VAREGR x ENHED x Tid, row-major: 2 groups, 2 units (100 index, 300 yoy), 2 months
    return {
        "dataset": {
            "dimension": {
                "id": ["VAREGR", "ENHED", "Tid"],
                "size": [2, 2, 2],
                "VAREGR": {
                    "category": {
                        "index": {"01": 0, "04": 1},
                        "label": {"01": "Food", "04": "Housing"},
                    }
                },
                "ENHED": {"category": {"index": {"100": 0, "300": 1}}},
                "Tid": {"category": {"index": {"2026M09": 0, "2026M10": 1}}},
            },
            "value": [110.5, 111.0, 2.1, 2.4, 120.0, 120.5, None, 3.0],
        }
    }


EXPECTED = [
    PricePoint("01", "Food", 2026, 9, 110.5, 2.1),
    PricePoint("01", "Food", 2026, 10, 111.0, 2.4),
    PricePoint("04", "Housing", 2026, 9, 120.0, None),
    PricePoint("04", "Housing", 2026, 10, 120.5, 3.0),
]


def test_category_map_parses() -> None:
    assert parse_category_map("") == {}
    assert parse_category_map(" Food & drink=01 ; Housing=04;") == {
        "Food & drink": "01",
        "Housing": "04",
    }


@pytest.mark.parametrize("text", ["Food", "=01", "Food="])
def test_category_map_rejects_bad_entries(text: str) -> None:
    with pytest.raises(ValueError):
        parse_category_map(text)


def test_settings_default_is_empty_and_parses() -> None:
    base: dict[str, Any] = {"database_url": "postgresql://u@h/db", "home_lat": 1, "home_lon": 2}
    assert Settings(_env_file=None, **base).inflation_category_map == ""  # type: ignore[call-arg]
    s = Settings(_env_file=None, inflation_category_map="A=01;B=04", **base)  # type: ignore[call-arg]
    assert parse_category_map(s.inflation_category_map) == {"A": "01", "B": "04"}


def test_parse_jsonstat() -> None:
    assert parse_jsonstat(_body()) == EXPECTED


@pytest.mark.parametrize(
    "body", [[], {}, {"dataset": {}}, {"dataset": {"dimension": {"id": ["X"]}, "value": []}}]
)
def test_parse_rejects_bad_payload(body: object) -> None:
    with pytest.raises(InflationFetchError):
        parse_jsonstat(body)


async def test_fetch_prices_posts_the_query() -> None:
    with respx.mock:
        route = respx.post(DATA_URL).respond(json=_body())
        async with httpx.AsyncClient() as client:
            assert await fetch_prices(client, ["01", "04"]) == EXPECTED
    sent = json.loads(route.calls[0].request.content)
    assert sent["table"] == "PRIS01" and sent["format"] == "JSONSTAT"
    by_code = {v["code"]: v["values"] for v in sent["variables"]}
    assert by_code["VAREGR"] == ["01", "04"] and by_code["ENHED"] == ["100", "300"]


async def test_fetch_prices_http_error() -> None:
    with respx.mock:
        respx.post(DATA_URL).respond(500)
        async with httpx.AsyncClient() as client:
            with pytest.raises(InflationFetchError):
                await fetch_prices(client, ["01"])


async def test_source_maps_groups_and_attributes() -> None:
    source = InflationSource({"Food & drink": "01"}, 1440, 4320)
    with respx.mock:
        respx.post(DATA_URL).respond(json=_body())
        records = await source.fetch()
    assert [r.external_id for r in records] == ["01:2026-09", "01:2026-10"]
    last = records[1]
    assert last.kind == "pris"
    assert last.observed_at == datetime(2026, 10, 1, tzinfo=UTC)
    assert last.payload == {
        "group": "Food & drink",
        "code": "01",
        "label": "Food",
        "period": "2026-10",
        "index": 111.0,
        "yoy_pct": 2.4,
        "attribution": ATTRIBUTION,
    }
    assert "Statistics Denmark" in ATTRIBUTION


async def test_unmapped_config_makes_no_request_and_no_records() -> None:
    with respx.mock:  # any request would raise
        assert await InflationSource({}, 1440, 4320).fetch() == []


def test_registry_has_inflation_only_when_mapped() -> None:
    base: dict[str, Any] = {"database_url": "postgresql://u@h/db", "home_lat": 1, "home_lon": 2}
    off = [s.name for s in default_registry(Settings(_env_file=None, **base)).all()]  # type: ignore[call-arg]
    on = default_registry(Settings(_env_file=None, inflation_category_map="A=01", **base)).all()  # type: ignore[call-arg]
    assert "inflation" not in off
    src = next(s for s in on if s.name == "inflation")
    assert src.interval_minutes == 1440
