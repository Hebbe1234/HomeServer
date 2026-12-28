import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import respx

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.jellyfin.client import JellyfinFetchError, fetch_media, fetch_movies
from homeserver.sources.jellyfin.source import JellyfinSource

FIX = Path(__file__).parent.parent / "fixtures" / "jellyfin"
BASE = "http://jellyfin.test:8096"


def _load(name: str) -> object:
    return json.loads((FIX / name).read_text())


def _mock(router: respx.MockRouter) -> None:
    router.get(f"{BASE}/Users").respond(json=_load("users.json"))
    router.get(f"{BASE}/Items", params={"IncludeItemTypes": "Movie,Series"}).respond(
        json=_load("media.json")
    )
    router.get(f"{BASE}/Items", params={"IncludeItemTypes": "Movie,Episode"}).respond(
        json=_load("storage.json")
    )
    router.get(f"{BASE}/Items", params={"UserId": "u1"}).respond(json=_load("items_u1.json"))
    router.get(f"{BASE}/Items", params={"UserId": "u2"}).respond(json=_load("items_u2.json"))


async def test_client_merges_users_and_sends_key() -> None:
    with respx.mock(assert_all_called=False) as router:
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
    first = [r for r in first if r.kind == "film"]
    second = [r for r in second if r.kind == "film"]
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


async def test_fetch_media_movies_and_series() -> None:
    with respx.mock(assert_all_called=False) as router:
        _mock(router)
        async with httpx.AsyncClient() as client:
            media = await fetch_media(client, BASE, "k")
    by_title = {m.title: m for m in media}
    series = by_title["The Bridge"]
    assert (series.kind, series.year, series.genres, series.runtime_min) == (
        "series",
        2011,
        ["Crime", "Drama"],
        60,
    )
    assert series.rating == 8.6 and series.official_rating == "TV-MA" and series.has_poster
    movie = by_title["Perfect Days"]
    assert movie.kind == "movie" and movie.runtime_min == 124
    assert movie.added == datetime(2026, 11, 1, 10, 0, tzinfo=UTC)


async def test_fetch_media_missing_fields_are_empty_not_errors() -> None:
    with respx.mock(assert_all_called=False) as router:
        _mock(router)
        async with httpx.AsyncClient() as client:
            media = await fetch_media(client, BASE, "k")
    bare = next(m for m in media if m.title == "Bare Item")
    assert (bare.year, bare.genres, bare.overview, bare.runtime_min) == (None, [], None, None)
    assert (bare.rating, bare.official_rating, bare.has_poster, bare.added) == (
        None,
        None,
        False,
        None,
    )


async def test_fetch_media_error_redacts_key() -> None:
    with respx.mock() as router:
        router.get(f"{BASE}/Users").respond(json=_load("users.json"))
        router.get(f"{BASE}/Items").respond(500)
        async with httpx.AsyncClient() as client:
            with pytest.raises(JellyfinFetchError) as exc:
                await fetch_media(client, BASE, "secretkey")
    assert "500" in str(exc.value) and "secretkey" not in str(exc.value)


async def test_source_emits_media_records_idempotently() -> None:
    with respx.mock() as router:
        _mock(router)
        source = JellyfinSource(BASE, "k", 360, 1440)
        first = [r for r in await source.fetch() if r.kind == "media"]
        second = [r for r in await source.fetch() if r.kind == "media"]
    assert len(first) == 3
    assert [r.external_id for r in first] == [r.external_id for r in second]
    series = next(r for r in first if r.payload["title"] == "The Bridge")
    assert series.external_id == "jellyfin-media:0f1e2d3c4b5a69788796a5b4c3d2e1f0"
    assert series.payload == {
        "kind": "series",
        "title": "The Bridge",
        "year": 2011,
        "genres": ["Crime", "Drama"],
        "overview": "A body is found on the Oresund bridge.",
        "runtime_min": 60,
        "rating": 8.6,
        "official_rating": "TV-MA",
        "has_poster": True,
        "tmdb_id": None,
        "added": "2026-11-05T08:30:00+00:00",
    }


async def test_source_emits_one_storage_snapshot_with_sizes() -> None:
    with respx.mock() as router:
        _mock(router)
        records = await JellyfinSource(BASE, "k", 360, 1440).fetch()
    (storage,) = [r for r in records if r.kind == "storage"]
    assert storage.external_id == "jellyfin-storage"
    assert storage.payload["items"] == [
        {
            "id": "m1",
            "kind": "movie",
            "title": "Perfect Days",
            "year": 2023,
            "size_bytes": 5000,  # both versions of the film
            "seasons": [],
        },
        {
            "id": "s1",
            "kind": "series",
            "title": "The Bridge",
            "year": None,
            "size_bytes": 650,
            "seasons": [  # specials last; a season with no file on disk is left out
                {"number": 1, "size_bytes": 300, "episodes": 2},
                {"number": 2, "size_bytes": 300, "episodes": 1},
                {"number": 0, "size_bytes": 50, "episodes": 1},
            ],
        },
    ]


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


async def test_fetch_media_asks_for_the_tmdb_id() -> None:
    with respx.mock() as router:
        router.get(f"{BASE}/Users").respond(json=_load("users.json"))
        items = router.get(f"{BASE}/Items").respond(
            json={"Items": [{"Id": "a", "Name": "A", "ProviderIds": {"Tmdb": "603"}}]}
        )
        async with httpx.AsyncClient() as client:
            media = await fetch_media(client, BASE, "k")

    assert media[0].tmdb_id == 603
    assert "ProviderIds" in items.calls[0].request.url.params["Fields"]
