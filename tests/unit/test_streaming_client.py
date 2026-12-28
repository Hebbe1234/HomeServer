import json
from pathlib import Path

import httpx
import pytest
import respx

from homeserver.sources.streaming.client import (
    Provider,
    TmdbFetchError,
    TmdbMovie,
    fetch_dk_providers,
    fetch_titles,
    search_movies,
)

KEY = "sekrit-tmdb-key"
SEARCH = json.loads(Path("tests/fixtures/streaming/search.json").read_text())
PROVIDERS = json.loads(Path("tests/fixtures/streaming/providers.json").read_text())
SEARCH_URL = "https://api.themoviedb.org/3/search/movie"


async def test_search_parses_results() -> None:
    with respx.mock:
        route = respx.get(SEARCH_URL).respond(json=SEARCH)
        async with httpx.AsyncClient() as client:
            found = await search_movies(client, KEY, "The Matrix")
    assert found == [
        TmdbMovie(603, "The Matrix", 1999),
        TmdbMovie(604, "The Matrix Reloaded", 2003),
        TmdbMovie(999, "The Matrix", None),
    ]
    assert route.calls.last.request.url.params["query"] == "The Matrix"
    assert route.calls.last.request.url.params["api_key"] == KEY


async def test_dk_flatrate_only() -> None:
    with respx.mock:
        respx.get("https://api.themoviedb.org/3/movie/603/watch/providers").respond(json=PROVIDERS)
        async with httpx.AsyncClient() as client:
            result = await fetch_dk_providers(client, KEY, 603)
    assert result == [Provider(8, "Netflix"), Provider(337, "Disney Plus")]


async def test_dk_free_listings_count_once_and_ads_do_not() -> None:
    drtv = {"provider_id": 620, "provider_name": "DRTV"}
    library = {"provider_id": 443, "provider_name": "Filmstriben"}
    ads = {"provider_id": 1, "provider_name": "Ads Only"}
    body = {"results": {"DK": {"flatrate": [library], "free": [drtv, library], "ads": [ads]}}}
    with respx.mock:
        respx.get("https://api.themoviedb.org/3/movie/2/watch/providers").respond(json=body)
        async with httpx.AsyncClient() as client:
            result = await fetch_dk_providers(client, KEY, 2)
    assert result == [Provider(443, "Filmstriben"), Provider(620, "DRTV")]


async def test_no_dk_entry_is_empty() -> None:
    with respx.mock:
        respx.get("https://api.themoviedb.org/3/movie/1/watch/providers").respond(
            json={"id": 1, "results": {}}
        )
        async with httpx.AsyncClient() as client:
            assert await fetch_dk_providers(client, KEY, 1) == []


@pytest.mark.parametrize("status", [401, 429, 500])
async def test_http_errors_hide_key(status: int) -> None:
    with respx.mock:
        respx.get(SEARCH_URL).respond(status)
        async with httpx.AsyncClient() as client:
            with pytest.raises(TmdbFetchError) as info:
                await search_movies(client, KEY, "x")
    assert str(status) in str(info.value)
    assert KEY not in str(info.value)


async def test_transport_error_hides_key() -> None:
    with respx.mock:
        respx.get(SEARCH_URL).mock(side_effect=httpx.ConnectError(f"boom {KEY}"))
        async with httpx.AsyncClient() as client:
            with pytest.raises(TmdbFetchError) as info:
                await search_movies(client, KEY, "x")
    assert KEY not in str(info.value)


async def test_discover_params_and_parsing() -> None:
    from homeserver.sources.streaming.client import DiscoverMovie, discover_movies

    body = {
        "results": [
            {
                "id": 11,
                "title": "Rashomon",
                "release_date": "1950-08-25",
                "genre_ids": [18, 9648],
                "original_language": "ja",
                "vote_average": 8.2,
                "vote_count": 5000,
                "poster_path": "/r.jpg",
            }
        ]
    }
    with respx.mock:
        route = respx.get("https://api.themoviedb.org/3/discover/movie").respond(json=body)
        async with httpx.AsyncClient() as client:
            found = await discover_movies(
                client,
                KEY,
                genre_id=18,
                original_languages=("ja", "ko"),
                year_from=1940,
                year_to=1969,
                min_vote_average=7.2,
                min_votes=500,
                max_runtime=110,
            )
    assert found == [DiscoverMovie(11, "Rashomon", 1950, (18, 9648), "ja", 8.2, 5000, "/r.jpg")]
    p = route.calls.last.request.url.params
    assert p["with_genres"] == "18"
    assert p["with_original_language"] == "ja|ko"
    assert p["primary_release_date.gte"] == "1940-01-01"
    assert p["primary_release_date.lte"] == "1969-12-31"
    assert p["vote_average.gte"] == "7.2"
    assert p["vote_count.gte"] == "500"
    assert p["with_runtime.lte"] == "110"
    assert p["api_key"] == KEY


async def test_discover_minimal_and_error_hides_key() -> None:
    from homeserver.sources.streaming.client import discover_movies

    with respx.mock:
        route = respx.get("https://api.themoviedb.org/3/discover/movie").respond(
            json={"results": [{"id": 1}]}
        )
        async with httpx.AsyncClient() as client:
            found = await discover_movies(client, KEY)
        assert found[0].year is None and found[0].title == ""
        assert "with_genres" not in route.calls.last.request.url.params
        respx.get("https://api.themoviedb.org/3/discover/movie").respond(status_code=500)
        async with httpx.AsyncClient() as client:
            with pytest.raises(TmdbFetchError) as exc:
                await discover_movies(client, KEY)
    assert KEY not in str(exc.value)


async def test_fetch_movie_meta_parses_and_tolerates_errors() -> None:
    from homeserver.sources.streaming.client import fetch_movie_meta

    with respx.mock:
        respx.get("https://api.themoviedb.org/3/movie/5").respond(
            json={"genres": [{"id": 18, "name": "Drama"}], "original_language": "ja"}
        )
        respx.get("https://api.themoviedb.org/3/movie/6").respond(status_code=404)
        async with httpx.AsyncClient() as client:
            assert await fetch_movie_meta(client, KEY, 5) == ((18,), "ja")
            assert await fetch_movie_meta(client, KEY, 6) is None


@respx.mock
async def test_titles_count_as_danish_only_when_tmdb_has_a_danish_one() -> None:
    def movie(tmdb_id: int, title: str, original: str, language: str) -> None:
        respx.get(f"https://api.themoviedb.org/3/movie/{tmdb_id}").respond(
            json={"title": title, "original_title": original, "original_language": language}
        )

    movie(1, "Chihiro og heksene", "千と千尋の神隠し", "ja")
    movie(2, "千年女優", "千年女優", "ja")  # untranslated: TMDB hands back the original
    movie(3, "Idioterne", "Idioterne", "da")
    async with httpx.AsyncClient() as client:
        found = [await fetch_titles(client, "k", i) for i in (1, 2, 3)]

    assert [t.danish for t in found] == ["Chihiro og heksene", None, "Idioterne"]
