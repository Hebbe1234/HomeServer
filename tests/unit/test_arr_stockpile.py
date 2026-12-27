import json

import httpx
import pytest
import respx

from homeserver.core.config import Settings
from homeserver.sources.arr.client import (
    ArrService,
    StockpileDisabledError,
    StockpileRefusedError,
    add_movie,
    lookup_movie,
    undo_add,
)

RADARR = ArrService("radarr", "http://radarr.test:7878", "secretkey")


def _settings(**extra: object) -> Settings:
    return Settings(  # type: ignore[call-arg, arg-type]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )


ON = _settings(rainy_stockpile_enabled=True)
OFF = _settings()
BASE = RADARR.url + "/api/v3"


async def test_lookup_movie() -> None:
    with respx.mock() as router:
        route = router.get(f"{BASE}/movie/lookup").respond(json=[{"title": "Heat", "tmdbId": 949}])
        async with httpx.AsyncClient() as c:
            assert (await lookup_movie(c, RADARR, 949)) == {"title": "Heat", "tmdbId": 949}
        assert route.calls[0].request.url.params["term"] == "tmdb:949"
        router.get(f"{BASE}/movie/lookup").respond(json=[])
        async with httpx.AsyncClient() as c:
            assert await lookup_movie(c, RADARR, 1) is None


async def test_add_movie_posts_with_first_profile_and_root() -> None:
    with respx.mock() as router:
        router.get(f"{BASE}/movie/lookup").respond(json=[{"title": "Heat"}])
        router.get(f"{BASE}/qualityprofile").respond(json=[{"id": 4}, {"id": 5}])
        router.get(f"{BASE}/rootfolder").respond(json=[{"path": "/data/movies"}])
        post = router.post(f"{BASE}/movie").respond(json={"id": 12, "title": "Heat"})
        async with httpx.AsyncClient() as c:
            out = await add_movie(c, RADARR, ON, 949)
        assert out["id"] == 12
        assert json.loads(post.calls[0].request.content) == {
            "tmdbId": 949,
            "title": "Heat",
            "qualityProfileId": 4,
            "rootFolderPath": "/data/movies",
            "monitored": True,
            "addOptions": {"searchForMovie": True},
        }


async def test_add_movie_uses_overrides() -> None:
    settings = _settings(
        rainy_stockpile_enabled=True,
        rainy_stockpile_quality_profile_id=9,
        rainy_stockpile_root_folder="/x",
    )
    with respx.mock() as router:
        router.get(f"{BASE}/movie/lookup").respond(json=[{"title": "Heat"}])
        post = router.post(f"{BASE}/movie").respond(json={"id": 1})
        async with httpx.AsyncClient() as c:
            await add_movie(c, RADARR, settings, 949, search=False)
        body = json.loads(post.calls[0].request.content)
        assert body["qualityProfileId"] == 9 and body["rootFolderPath"] == "/x"
        assert body["addOptions"] == {"searchForMovie": False}


async def test_undo_unmonitors_and_deletes_when_no_file() -> None:
    with respx.mock() as router:
        router.get(f"{BASE}/movie/12").respond(json={"id": 12, "hasFile": False, "monitored": True})
        put = router.put(f"{BASE}/movie/12").respond(json={})
        delete = router.delete(f"{BASE}/movie/12").respond(200)
        async with httpx.AsyncClient() as c:
            await undo_add(c, RADARR, ON, 12)
        assert json.loads(put.calls[0].request.content)["monitored"] is False
        assert delete.called


async def test_undo_refuses_downloaded_film() -> None:
    with respx.mock(assert_all_called=False) as router:
        router.get(f"{BASE}/movie/12").respond(json={"id": 12, "hasFile": True, "sizeOnDisk": 5})
        put = router.put(f"{BASE}/movie/12")
        delete = router.delete(f"{BASE}/movie/12")
        async with httpx.AsyncClient() as c:
            with pytest.raises(StockpileRefusedError):
                await undo_add(c, RADARR, ON, 12)
        assert not put.called and not delete.called


async def test_write_methods_refuse_when_disabled() -> None:
    with respx.mock() as router:
        async with httpx.AsyncClient() as c:
            with pytest.raises(StockpileDisabledError):
                await add_movie(c, RADARR, OFF, 949)
            with pytest.raises(StockpileDisabledError):
                await undo_add(c, RADARR, OFF, 12)
        assert not router.calls
