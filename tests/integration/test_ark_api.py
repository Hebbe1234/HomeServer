import httpx
import respx
from fastapi import FastAPI

from homeserver import ark
from homeserver.core.config import Settings
from homeserver.main import create_app
from tests.helpers import FixedClock
from tests.integration.test_fjord_api import NOW
from tests.integration.test_mcp import connect

SUGGEST = "http://kiwix:8080/suggest"
HIT = [{"value": "Aalborg", "label": "Aalborg", "kind": "path", "path": "Aalborg"}]


def _app(database_url: str, ark_url: str | None) -> FastAPI:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57, ark_url=ark_url)
    return create_app(settings, clock=FixedClock(NOW))


async def _get(app: FastAPI, params: dict[str, str]) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as client:
        return await client.get("/ark/link", params=params)


@respx.mock
async def test_link_off_returns_null_without_network(database_url: str) -> None:
    route = respx.get(SUGGEST).respond(json=HIT)
    response = await _get(_app(database_url, None), {"title": "Aalborg"})
    assert response.status_code == 200 and response.json() == {"url": None}
    assert route.call_count == 0


@respx.mock
async def test_link_on_returns_article_url(database_url: str) -> None:
    ark.clear_cache()
    respx.get(SUGGEST).respond(json=HIT)
    response = await _get(
        _app(database_url, "http://kiwix:8080"), {"title": "Aalborg", "lang": "da"}
    )
    assert response.json() == {"url": "http://kiwix:8080/content/wikipedia_da_all_maxi/Aalborg"}


@respx.mock
async def test_link_unknown_is_null(database_url: str) -> None:
    ark.clear_cache()
    respx.get(SUGGEST).respond(json=[])
    response = await _get(_app(database_url, "http://kiwix:8080"), {"title": "Zzzz"})
    assert response.json() == {"url": None}


@respx.mock
async def test_mcp_get_ark_link(database_url: str) -> None:
    ark.clear_cache()
    respx.get(SUGGEST).respond(json=HIT)
    app = _app(database_url, "http://kiwix:8080")
    async with connect(app) as client:
        result = await client.call_tool("get_ark_link", {"title": "Aalborg", "lang": "da"})
    assert result.is_error is False
    assert result.structured_content == {
        "url": "http://kiwix:8080/content/wikipedia_da_all_maxi/Aalborg"
    }


@respx.mock
async def test_mcp_get_ark_link_off(database_url: str) -> None:
    route = respx.get(SUGGEST).respond(json=HIT)
    async with connect(_app(database_url, None)) as client:
        result = await client.call_tool("get_ark_link", {"title": "Aalborg"})
    assert result.structured_content == {"url": None}
    assert route.call_count == 0
