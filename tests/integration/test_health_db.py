from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from homeserver.core.config import Settings
from homeserver.main import create_app


async def _get_health(database_url: str) -> tuple[int, dict[str, Any]]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        response = await client.get("/health")
    return response.status_code, response.json()


@pytest.mark.usefixtures("engine")
async def test_health_reports_db_up(database_url: str) -> None:
    status, body = await _get_health(database_url)
    assert status == 200
    # Fresh schema, no fetch has happened yet: no source has ever succeeded.
    assert body["status"] == "degraded"
    assert body["db"] == "up"
    assert body["sources"] == {
        "degraded": [
            "weather",
            "weather_forecast",
            "climate",
            "electricity",
            "fuel",
            "space_weather",
            "fjord",
            "nature",
            "folketing",
            "arr",
            "whats_on",
            "meter",
            "server",
            "squeeze",
            "runway",
            "data_diet",
        ]
    }


async def test_health_reports_db_down(database_url: str) -> None:
    status, body = await _get_health("postgresql://nobody@127.0.0.1:1/nope?connect_timeout=2")
    assert status == 503
    assert body == {"status": "down", "db": "down"}
