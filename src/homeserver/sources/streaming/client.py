"""TMDB client: movie search and Danish flatrate watch providers (data from JustWatch via TMDB)."""

from dataclasses import dataclass
from typing import Any

import httpx

BASE = "https://api.themoviedb.org/3"
COUNTRY = "DK"


class TmdbFetchError(Exception):
    """TMDB could not be read (the message never contains the API key)."""


@dataclass(frozen=True)
class TmdbMovie:
    tmdb_id: int
    title: str
    year: int | None


@dataclass(frozen=True)
class Provider:
    provider_id: int
    name: str


async def _get(client: httpx.AsyncClient, path: str, api_key: str, **params: str) -> Any:
    try:
        response = await client.get(f"{BASE}{path}", params={"api_key": api_key, **params})
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        raise TmdbFetchError(f"tmdb request failed: HTTP {exc.response.status_code}") from None
    except (httpx.HTTPError, ValueError) as exc:
        raise TmdbFetchError(f"tmdb request failed: {type(exc).__name__}") from None


def _year(release_date: object) -> int | None:
    if isinstance(release_date, str) and release_date[:4].isdigit():
        return int(release_date[:4])
    return None


async def search_movies(client: httpx.AsyncClient, api_key: str, title: str) -> list[TmdbMovie]:
    """Search by title; the release year is compared by the matcher, not filtered by TMDB."""
    data = await _get(client, "/search/movie", api_key, query=title)
    return [
        TmdbMovie(int(r["id"]), str(r.get("title") or ""), _year(r.get("release_date")))
        for r in data.get("results", [])
    ]


async def fetch_dk_providers(
    client: httpx.AsyncClient, api_key: str, tmdb_id: int
) -> list[Provider]:
    """Danish flatrate (subscription) providers of a movie, empty when none are listed."""
    data = await _get(client, f"/movie/{tmdb_id}/watch/providers", api_key)
    dk = (data.get("results") or {}).get(COUNTRY) or {}
    return [
        Provider(int(p["provider_id"]), str(p["provider_name"])) for p in dk.get("flatrate", [])
    ]
