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
