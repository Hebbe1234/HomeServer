from pathlib import Path

import httpx
import pytest

from homeserver.core.config import Settings
from homeserver.main import create_app

INDEX = "<!doctype html><title>HomeServer</title><div id=root></div>"
ASSET = "console.log('app');"


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text(INDEX)
    (tmp_path / "assets" / "index-abc123.js").write_text(ASSET)
    (tmp_path / "favicon.svg").write_text("<svg/>")
    return tmp_path


def make_client(web_dist: Path | None) -> httpx.AsyncClient:
    settings = Settings(
        database_url="postgresql+psycopg://u:p@localhost/db",
        home_lat=1,
        home_lon=2,
        web_dist=str(web_dist) if web_dist is not None else None,
    )
    app = create_app(settings)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")


async def test_root_serves_the_app_without_caching(dist: Path) -> None:
    async with make_client(dist) as client:
        response = await client.get("/")
    assert response.status_code == 200
    assert response.text == INDEX
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-cache"


async def test_client_side_routes_fall_back_to_index(dist: Path) -> None:
    async with make_client(dist) as client:
        response = await client.get("/day/2027-02-09")
    assert response.status_code == 200
    assert response.text == INDEX
    assert response.headers["cache-control"] == "no-cache"


async def test_hashed_assets_are_cached_for_a_long_time(dist: Path) -> None:
    async with make_client(dist) as client:
        response = await client.get("/assets/index-abc123.js")
    assert response.status_code == 200
    assert response.text == ASSET
    assert "immutable" in response.headers["cache-control"]
    assert "max-age=31536000" in response.headers["cache-control"]


async def test_missing_asset_is_a_404_not_the_app(dist: Path) -> None:
    async with make_client(dist) as client:
        response = await client.get("/assets/index-gone.js")
    assert response.status_code == 404
    assert INDEX not in response.text


async def test_other_files_in_the_build_are_served_as_they_are(dist: Path) -> None:
    async with make_client(dist) as client:
        response = await client.get("/favicon.svg")
    assert response.status_code == 200
    assert response.text == "<svg/>"
    assert response.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize(
    "path",
    [
        "/health/nope",
        "/weather/nope",
        "/tasks/nope",
        "/events/nope",
        "/sources/nope",
        "/oauth/nope",
        "/today",
        "/today/nope",
        "/api/nope",
    ],
)
async def test_unknown_api_paths_stay_json_404(dist: Path, path: str) -> None:
    async with make_client(dist) as client:
        response = await client.get(path)
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"detail": "Not Found"}


async def test_existing_api_routes_are_not_shadowed(dist: Path) -> None:
    async with make_client(dist) as client:
        response = await client.get("/openapi.json")
    assert response.headers["content-type"] == "application/json"
    assert "/weather/current" in response.json()["paths"]


async def test_only_get_serves_the_app(dist: Path) -> None:
    async with make_client(dist) as client:
        response = await client.post("/", content=b"x")
    assert response.status_code == 405


async def test_path_traversal_cannot_leave_the_build_directory(dist: Path) -> None:
    (dist.parent / "secret.txt").write_text("secret")
    async with make_client(dist) as client:
        response = await client.get("/%2e%2e/secret.txt")
    assert "secret" not in response.text
    assert response.text == INDEX or response.status_code == 404


async def test_without_a_build_the_root_is_the_normal_json_404() -> None:
    async with make_client(None) as client:
        response = await client.get("/")
    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


async def test_a_missing_build_directory_does_not_break_startup(tmp_path: Path) -> None:
    async with make_client(tmp_path / "does-not-exist") as client:
        response = await client.get("/")
    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}
