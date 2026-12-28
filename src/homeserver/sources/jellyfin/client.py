import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx

TIMEOUT_SECONDS = 15.0

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class JellyfinFetchError(Exception):
    """The Jellyfin server could not be read (the message never contains the API key)."""


@dataclass(frozen=True)
class JellyfinMovie:
    item_id: str
    title: str
    year: int | None
    added: datetime | None
    tmdb_id: int | None
    imdb_id: str | None
    played: bool
    last_played: datetime | None


@dataclass(frozen=True)
class JellyfinMedia:
    item_id: str
    kind: str  # "movie" | "series"
    title: str
    year: int | None
    genres: list[str]
    overview: str | None
    runtime_min: int | None
    rating: float | None
    official_rating: str | None
    has_poster: bool
    added: datetime | None
    tmdb_id: int | None = None


@dataclass(frozen=True)
class JellyfinSeason:
    number: int | None  # 0 is Specials, None when Jellyfin does not say
    size_bytes: int
    episodes: int


@dataclass(frozen=True)
class JellyfinStored:
    item_id: str
    kind: str  # "movie" | "series"
    title: str
    year: int | None  # films only
    size_bytes: int
    seasons: list[JellyfinSeason]


def _dt(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        # Jellyfin sends 7 fractional digits and a Z suffix.
        head, _, frac = value.rstrip("Z").partition(".")
        return datetime.fromisoformat(f"{head}.{frac[:6]}+00:00" if frac else f"{head}+00:00")
    except ValueError:
        return None


async def _get(client: httpx.AsyncClient, url: str, params: dict[str, str] | None = None) -> Any:
    try:
        response = await client.get(url, params=params)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        raise JellyfinFetchError(
            f"jellyfin request failed: HTTP {exc.response.status_code}"
        ) from None
    except (httpx.HTTPError, ValueError) as exc:
        raise JellyfinFetchError(f"jellyfin request failed: {type(exc).__name__}") from None


async def fetch_movies(
    client: httpx.AsyncClient, base_url: str, api_key: str
) -> list[JellyfinMovie]:
    """All movies with play state merged over every user: played if anyone played, latest date."""
    base = base_url.rstrip("/")
    client.headers["X-Emby-Token"] = api_key
    users = await _get(client, f"{base}/Users")
    movies: dict[str, JellyfinMovie] = {}
    for user in users:
        data = await _get(
            client,
            f"{base}/Items",
            {
                "UserId": str(user["Id"]),
                "IncludeItemTypes": "Movie",
                "Recursive": "true",
                "Fields": "ProviderIds,DateCreated,ProductionYear",
            },
        )
        for item in data.get("Items", []):
            ud = item.get("UserData") or {}
            ids = item.get("ProviderIds") or {}
            tmdb = ids.get("Tmdb")
            last = _dt(ud.get("LastPlayedDate"))
            played = bool(ud.get("Played"))
            prev = movies.get(str(item["Id"]))
            if prev is not None:
                played = played or prev.played
                if prev.last_played and (last is None or prev.last_played > last):
                    last = prev.last_played
            movies[str(item["Id"])] = JellyfinMovie(
                item_id=str(item["Id"]),
                title=str(item["Name"]),
                year=item.get("ProductionYear"),
                added=_dt(item.get("DateCreated")),
                tmdb_id=int(tmdb)
                if tmdb and str(tmdb).isdigit()
                else (prev.tmdb_id if prev else None),
                imdb_id=ids.get("Imdb") or (prev.imdb_id if prev else None),
                played=played,
                last_played=last,
            )
    return list(movies.values())


async def fetch_media(
    client: httpx.AsyncClient, base_url: str, api_key: str
) -> list[JellyfinMedia]:
    """Movies and series with rich metadata; one pass with the first user (contents are shared)."""
    base = base_url.rstrip("/")
    client.headers["X-Emby-Token"] = api_key
    users = await _get(client, f"{base}/Users")
    if not users:
        return []
    data = await _get(
        client,
        f"{base}/Items",
        {
            "UserId": str(users[0]["Id"]),
            "IncludeItemTypes": "Movie,Series",
            "Recursive": "true",
            "Fields": (
                "Genres,Overview,DateCreated,ProductionYear,CommunityRating,OfficialRating,"
                "ProviderIds"
            ),
        },
    )
    out: list[JellyfinMedia] = []
    for item in data.get("Items", []):
        ticks = item.get("RunTimeTicks")
        rating = item.get("CommunityRating")
        tmdb = (item.get("ProviderIds") or {}).get("Tmdb")
        out.append(
            JellyfinMedia(
                item_id=str(item["Id"]),
                kind="series" if item.get("Type") == "Series" else "movie",
                title=str(item["Name"]),
                year=item.get("ProductionYear"),
                genres=[str(g) for g in item.get("Genres") or []],
                overview=item.get("Overview") or None,
                runtime_min=round(ticks / 600_000_000) if isinstance(ticks, int) else None,
                rating=float(rating) if isinstance(rating, int | float) else None,
                official_rating=item.get("OfficialRating") or None,
                has_poster=bool((item.get("ImageTags") or {}).get("Primary")),
                added=_dt(item.get("DateCreated")),
                tmdb_id=int(tmdb) if tmdb and str(tmdb).isdigit() else None,
            )
        )
    return out


async def fetch_provider_ids(
    client: httpx.AsyncClient, base_url: str, api_key: str, item_ids: list[str]
) -> dict[str, dict[str, str]]:
    """TMDB/TVDB/IMDb ids per Jellyfin item; items Jellyfin no longer has are left out."""
    base = base_url.rstrip("/")
    client.headers["X-Emby-Token"] = api_key
    users = await _get(client, f"{base}/Users")
    if not users:
        return {}
    data = await _get(
        client,
        f"{base}/Items",
        {"UserId": str(users[0]["Id"]), "Ids": ",".join(item_ids), "Fields": "ProviderIds"},
    )
    return {
        str(i["Id"]): {k: str(v) for k, v in (i.get("ProviderIds") or {}).items()}
        for i in data.get("Items", [])
    }


def _size(item: dict[str, Any]) -> int:
    """Bytes of every file version of an item; 0 for an item with no file (a missing episode)."""
    sizes = (source.get("Size") for source in item.get("MediaSources") or [])
    return sum(size for size in sizes if isinstance(size, int))


async def fetch_storage(
    client: httpx.AsyncClient, base_url: str, api_key: str
) -> list[JellyfinStored]:
    """Every film and series with a file on disk, series summed per season from their episodes."""
    base = base_url.rstrip("/")
    client.headers["X-Emby-Token"] = api_key
    users = await _get(client, f"{base}/Users")
    if not users:
        return []
    data = await _get(
        client,
        f"{base}/Items",
        {
            "UserId": str(users[0]["Id"]),
            "IncludeItemTypes": "Movie,Episode",
            "Recursive": "true",
            "Fields": "MediaSources,ProductionYear",
        },
    )
    films: list[JellyfinStored] = []
    names: dict[str, str] = {}
    seasons: dict[str, dict[int | None, list[int]]] = {}
    for item in data.get("Items", []):
        size = _size(item)
        if size <= 0:
            continue
        if item.get("Type") == "Episode":
            series_id = str(item.get("SeriesId") or item["Id"])
            names[series_id] = str(item.get("SeriesName") or item["Name"])
            number = item.get("ParentIndexNumber")
            seasons.setdefault(series_id, {}).setdefault(number, []).append(size)
        else:
            films.append(
                JellyfinStored(
                    str(item["Id"]),
                    "movie",
                    str(item["Name"]),
                    item.get("ProductionYear"),
                    size,
                    [],
                )
            )
    series = [
        JellyfinStored(
            series_id,
            "series",
            names[series_id],
            None,
            sum(sum(sizes) for sizes in by_season.values()),
            [
                JellyfinSeason(number, sum(sizes), len(sizes))
                # numbered seasons in order, then specials and unknown
                for number, sizes in sorted(
                    by_season.items(), key=lambda kv: (not kv[0], kv[0] or 0)
                )
            ],
        )
        for series_id, by_season in seasons.items()
    ]
    return films + series
