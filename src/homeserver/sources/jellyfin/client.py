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
