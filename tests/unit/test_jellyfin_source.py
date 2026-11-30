import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import respx

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.jellyfin.client import JellyfinFetchError, fetch_movies
from homeserver.sources.jellyfin.source import JellyfinSource

FIX = Path(__file__).parent.parent / "fixtures" / "jellyfin"
BASE = "http://jellyfin.test:8096"


def _load(name: str) -> object:
    return json.loads((FIX / name).read_text())


def _mock(router: respx.MockRouter) -> None:
    router.get(f"{BASE}/Users").respond(json=_load("users.json"))
    router.get(f"{BASE}/Items", params={"UserId": "u1"}).respond(json=_load("items_u1.json"))
    router.get(f"{BASE}/Items", params={"UserId": "u2"}).respond(json=_load("items_u2.json"))


async def test_client_merges_users_and_sends_key() -> None:
    with respx.mock(assert_all_called=True) as router:
        _mock(router)
        async with httpx.AsyncClient() as client:
            movies = await fetch_movies(client, BASE, "secretkey")
        assert router.calls[0].request.headers["X-Emby-Token"] == "secretkey"
    by_id = {m.item_id: m for m in movies}
    assert set(by_id) == {"m1", "m2"}
    m1 = by_id["m1"]
    assert (m1.title, m1.year, m1.tmdb_id, m1.imdb_id) == (
        "Perfect Days",
        2023,
        976893,
        "tt27503384",
    )
    assert m1.played is True
    assert m1.last_played == datetime(2026, 11, 20, 20, 0, tzinfo=UTC)  # latest over users
    assert m1.added == datetime(2026, 11, 1, 10, 0, tzinfo=UTC)
    assert by_id["m2"].played is False and by_id["m2"].last_played is None


async def test_client_http_error_has_no_key_in_message() -> None:
    with respx.mock() as router:
        router.get(f"{BASE}/Users").respond(401)
        async with httpx.AsyncClient() as client:
            with pytest.raises(JellyfinFetchError) as exc:
                await fetch_movies(client, BASE, "secretkey")
    assert "401" in str(exc.value) and "secretkey" not in str(exc.value)


async def test_client_connect_error() -> None:
    with respx.mock() as router:
        router.get(f"{BASE}/Users").mock(side_effect=httpx.ConnectError("boom"))
        async with httpx.AsyncClient() as client:
            with pytest.raises(JellyfinFetchError):
                await fetch_movies(client, BASE, "k")


async def test_source_one_record_per_movie_idempotent() -> None:
    with respx.mock() as router:
        _mock(router)
        source = JellyfinSource(BASE, "k", 360, 1440)
        first = await source.fetch()
        second = await source.fetch()
    assert [(r.source, r.kind, r.external_id) for r in first] == [
        ("jellyfin", "film", "jellyfin:m1"),
        ("jellyfin", "film", "jellyfin:m2"),
    ]
    assert [r.external_id for r in first] == [r.external_id for r in second]
    assert first[0].observed_at == datetime(2026, 11, 1, 10, 0, tzinfo=UTC)
    assert first[0].payload == {
        "title": "Perfect Days",
        "year": 2023,
        "tmdb_id": 976893,
        "imdb_id": "tt27503384",
        "played": True,
        "last_played": "2026-11-20T20:00:00+00:00",
    }


async def test_source_unreachable_raises() -> None:
    with respx.mock() as router:
        router.get(f"{BASE}/Users").mock(side_effect=httpx.ConnectError("boom"))
        with pytest.raises(JellyfinFetchError):
            await JellyfinSource(BASE, "k", 360, 1440).fetch()


def _settings(**extra: object) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )


def _names(settings: Settings) -> list[str]:
    return [s.name for s in default_registry(settings).all()]


def test_registered_with_url_and_key() -> None:
    assert "jellyfin" in _names(_settings(jellyfin_url=BASE, jellyfin_api_key="k"))


@pytest.mark.parametrize("extra", [{}, {"jellyfin_url": ""}, {"jellyfin_url": BASE}])
def test_off_without_url_or_key(extra: dict[str, str]) -> None:
    assert "jellyfin" not in _names(_settings(**extra))


def test_defaults() -> None:
    s = _settings(jellyfin_url="")
    assert s.jellyfin_url is None
    assert (s.jellyfin_interval_minutes, s.jellyfin_max_age_minutes) == (360, 1440)
