"""TMDB client: movie search and Danish watch providers (data from JustWatch via TMDB)."""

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
    vote_count: int = 0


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
        TmdbMovie(
            int(r["id"]),
            str(r.get("title") or ""),
            _year(r.get("release_date")),
            int(r.get("vote_count") or 0),
        )
        for r in data.get("results", [])
    ]


async def fetch_dk_providers(
    client: httpx.AsyncClient, api_key: str, tmdb_id: int
) -> list[Provider]:
    """Danish subscription and free providers of a movie, empty when none are listed. DRTV and
    Filmstriben are mostly listed as free; ad-supported listings are left out."""
    data = await _get(client, f"/movie/{tmdb_id}/watch/providers", api_key)
    dk = (data.get("results") or {}).get(COUNTRY) or {}
    found = {
        int(p["provider_id"]): str(p["provider_name"])
        for kind in ("flatrate", "free")
        for p in dk.get(kind, [])
    }
    return [Provider(provider_id, name) for provider_id, name in found.items()]


@dataclass(frozen=True)
class DiscoverMovie:
    tmdb_id: int
    title: str
    year: int | None
    genre_ids: tuple[int, ...]
    original_language: str
    vote_average: float
    vote_count: int
    poster_path: str | None = None


async def discover_movies(
    client: httpx.AsyncClient,
    api_key: str,
    *,
    genre_id: int | None = None,
    original_languages: tuple[str, ...] = (),
    year_from: int | None = None,
    year_to: int | None = None,
    min_vote_average: float | None = None,
    min_votes: int | None = None,
    max_runtime: int | None = None,
) -> list[DiscoverMovie]:
    """TMDB discover, best rated first. Discover results carry no runtime, so it is filtered
    server-side only (`with_runtime.lte`). Several languages are OR-ed (pipe)."""
    params: dict[str, str] = {"sort_by": "vote_average.desc", "include_adult": "false"}
    if genre_id is not None:
        params["with_genres"] = str(genre_id)
    if original_languages:
        params["with_original_language"] = "|".join(original_languages)
    if year_from is not None:
        params["primary_release_date.gte"] = f"{year_from}-01-01"
    if year_to is not None:
        params["primary_release_date.lte"] = f"{year_to}-12-31"
    if min_vote_average is not None:
        params["vote_average.gte"] = str(min_vote_average)
    if min_votes is not None:
        params["vote_count.gte"] = str(min_votes)
    if max_runtime is not None:
        params["with_runtime.lte"] = str(max_runtime)
    data = await _get(client, "/discover/movie", api_key, **params)
    return [
        DiscoverMovie(
            int(r["id"]),
            str(r.get("title") or ""),
            _year(r.get("release_date")),
            tuple(int(g) for g in r.get("genre_ids", [])),
            str(r.get("original_language") or ""),
            float(r.get("vote_average") or 0.0),
            int(r.get("vote_count") or 0),
            r.get("poster_path") or None,
        )
        for r in data.get("results", [])
    ]


async def fetch_movie_meta(
    client: httpx.AsyncClient, api_key: str, tmdb_id: int
) -> tuple[tuple[int, ...], str] | None:
    """Genre ids and original language of one movie (None when TMDB does not know it)."""
    try:
        data = await _get(client, f"/movie/{tmdb_id}", api_key)
    except TmdbFetchError:
        return None
    genres = tuple(int(g["id"]) for g in data.get("genres", []))
    return genres, str(data.get("original_language") or "")


async def fetch_poster_path(
    client: httpx.AsyncClient, api_key: str, tmdb_id: int, *, series: bool = False
) -> str | None:
    """TMDB's poster path of one movie or series (`/abc.jpg`), None when it has none."""
    data = await _get(client, f"/{'tv' if series else 'movie'}/{tmdb_id}", api_key)
    path = data.get("poster_path")
    return path if isinstance(path, str) else None


CAST_SHOWN = 5


@dataclass(frozen=True)
class Details:
    """What TMDB says about one movie or series; anything it does not know is empty."""

    overview: str | None
    runtime_min: int | None
    rating: float | None  # 0-10, None without votes
    directors: list[str]  # a series: its creators
    cast: list[str]
    genres: list[str]
    seasons: int | None


async def fetch_details(
    client: httpx.AsyncClient, api_key: str, tmdb_id: int, *, series: bool = False
) -> Details:
    path = f"/{'tv' if series else 'movie'}/{tmdb_id}"
    data = await _get(client, path, api_key, append_to_response="credits")
    credits = data.get("credits") or {}
    if series:
        directors = [p["name"] for p in data.get("created_by") or []]
        runtime = next(iter(data.get("episode_run_time") or []), None)
    else:
        directors = [p["name"] for p in credits.get("crew", []) if p.get("job") == "Director"]
        runtime = data.get("runtime")
    rated = data.get("vote_count") and data.get("vote_average")
    return Details(
        overview=data.get("overview") or None,
        runtime_min=runtime or None,
        rating=round(float(data["vote_average"]), 1) if rated else None,
        directors=[str(n) for n in directors],
        cast=[str(p["name"]) for p in credits.get("cast", [])[:CAST_SHOWN]],
        genres=[str(g["name"]) for g in data.get("genres", [])],
        seasons=data.get("number_of_seasons") if series else None,
    )


async def fetch_genre_names(client: httpx.AsyncClient, api_key: str, tmdb_id: int) -> list[str]:
    """The genre names of one movie, the same names the Jellyfin library uses."""
    data = await _get(client, f"/movie/{tmdb_id}", api_key)
    return [str(g["name"]) for g in data.get("genres", [])]


@dataclass(frozen=True)
class Titles:
    danish: str | None  # None when TMDB has no Danish title
    original: str | None


async def fetch_titles(client: httpx.AsyncClient, api_key: str, tmdb_id: int) -> Titles:
    """The Danish and the original title of one movie.

    TMDB answers with the original title when there is no Danish one; that only counts as Danish
    for a Danish film.
    """
    data = await _get(client, f"/movie/{tmdb_id}", api_key, language="da-DK")
    title, original = data.get("title") or None, data.get("original_title") or None
    danish = title if title != original or data.get("original_language") == "da" else None
    return Titles(danish, original)
