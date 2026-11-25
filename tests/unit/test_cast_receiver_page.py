import shutil
from pathlib import Path

import httpx

from homeserver.core.config import Settings
from homeserver.main import create_app

PAGE = Path(__file__).resolve().parents[2] / "web" / "public" / "cast-receiver.html"


def test_receiver_page_references_sdk_and_day_screen() -> None:
    html = PAGE.read_text()
    sdk = "https://www.gstatic.com/cast/sdk/libs/caf_receiver/v3/cast_receiver_framework.js"
    assert sdk in html
    assert "disableIdleTimeout" in html
    assert 'src="/"' in html  # the Day screen, same origin
    assert "cursor: none" in html
    assert "overflow: hidden" in html


async def test_receiver_page_is_served_fresh(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<title>HomeServer</title>")
    shutil.copy(PAGE, tmp_path / "cast-receiver.html")
    settings = Settings(
        database_url="postgresql+psycopg://u:p@localhost/db",
        home_lat=1,
        home_lon=2,
        web_dist=str(tmp_path),
    )
    transport = httpx.ASGITransport(app=create_app(settings))
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        response = await client.get("/cast-receiver.html")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-cache"
    assert "cast_receiver_framework.js" in response.text
