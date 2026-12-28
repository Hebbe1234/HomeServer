"""Sonarr/Radarr v3 client: calendar, download queue and health. The key never reaches a message."""

import logging
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal

import httpx

from homeserver.core.config import Settings

TIMEOUT_SECONDS = 15.0

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

CalendarState = Literal["arrived", "upcoming"]


class ArrFetchError(Exception):
    """A Sonarr/Radarr service could not be read (the message never contains the API key)."""


@dataclass(frozen=True)
class ArrService:
    kind: str  # "sonarr" or "radarr"
    url: str
    api_key: str


def arr_service(settings: Settings, kind: str) -> ArrService | None:
    """The configured Sonarr or Radarr, or None when its URL or key is missing."""
    url, key = (
        (settings.sonarr_url, settings.sonarr_api_key)
        if kind == "sonarr"
        else (settings.radarr_url, settings.radarr_api_key)
    )
    return ArrService(kind, url, key.get_secret_value()) if url and key else None


@dataclass(frozen=True)
class CalendarItem:
    item_id: int
    title: str
    subtitle: str
    release: datetime | None
    state: CalendarState  # arrived: the file is on disk (hasFile); upcoming: not yet
    tmdb_id: int | None = None  # films only
    year: int | None = None  # films only
    file_added: datetime | None = None  # when the file landed on disk (arrived items)


@dataclass(frozen=True)
class QueueItem:
    title: str
    status: str
    progress: float | None  # 0..1
    timeleft: str | None


@dataclass(frozen=True)
class HealthIssue:
    level: str  # ok / notice / warning / error
    source: str
    message: str


@dataclass(frozen=True)
class InventoryItem:
    item_id: int
    title: str
    size_bytes: int
    added: datetime | None
    tags: tuple[int, ...]  # tag ids as Sonarr/Radarr report them
    tmdb_id: int | None = None
    imdb_id: str | None = None
    tvdb_id: int | None = None  # series only


def _dt(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


async def _get(
    client: httpx.AsyncClient, service: ArrService, path: str, params: dict[str, str] | None = None
) -> Any:
    try:
        response = await client.get(
            f"{service.url.rstrip('/')}/api/v3/{path}",
            params=params,
            headers={"X-Api-Key": service.api_key},
            timeout=TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        raise ArrFetchError(
            f"{service.kind} request failed: HTTP {exc.response.status_code}"
        ) from None
    except (httpx.HTTPError, ValueError) as exc:
        raise ArrFetchError(f"{service.kind} request failed: {type(exc).__name__}") from None


def _list(data: Any, service: ArrService) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        raise ArrFetchError(f"{service.kind} returned an unexpected response")
    return [d for d in data if isinstance(d, dict)]


def _file_added(raw: dict[str, Any], key: str) -> datetime | None:
    file = raw.get(key)
    return _dt(file.get("dateAdded")) if isinstance(file, dict) else None


def _episode(raw: dict[str, Any]) -> CalendarItem:
    series = raw.get("series") or {}
    code = f"S{int(raw.get('seasonNumber') or 0):02d}E{int(raw.get('episodeNumber') or 0):02d}"
    name = str(raw.get("title") or "").strip()
    return CalendarItem(
        item_id=int(raw["id"]),
        title=str(series.get("title") or raw.get("title") or ""),
        subtitle=f"{code} {name}".strip(),
        release=_dt(raw.get("airDateUtc")),
        state="arrived" if raw.get("hasFile") else "upcoming",
        file_added=_file_added(raw, "episodeFile"),
    )


def _movie(raw: dict[str, Any]) -> CalendarItem:
    release = next(
        (
            d
            for d in (_dt(raw.get(k)) for k in ("digitalRelease", "physicalRelease", "inCinemas"))
            if d
        ),
        None,
    )
    year = raw.get("year")
    tmdb = raw.get("tmdbId")
    return CalendarItem(
        item_id=int(raw["id"]),
        title=str(raw.get("title") or ""),
        subtitle=str(year) if year else "",
        release=release,
        state="arrived" if raw.get("hasFile") else "upcoming",
        tmdb_id=tmdb if isinstance(tmdb, int) else None,
        year=year if isinstance(year, int) else None,
        file_added=_file_added(raw, "movieFile"),
    )


async def fetch_calendar(
    client: httpx.AsyncClient, service: ArrService, start: date, end: date
) -> list[CalendarItem]:
    params = {"start": start.isoformat(), "end": end.isoformat()}
    if service.kind == "sonarr":
        params["includeSeries"] = "true"
        params["includeEpisodeFile"] = "true"
    raw = _list(await _get(client, service, "calendar", params), service)
    try:
        return [_episode(r) if service.kind == "sonarr" else _movie(r) for r in raw]
    except (KeyError, TypeError, ValueError):
        raise ArrFetchError(f"{service.kind} returned an unexpected calendar") from None


async def fetch_queue(client: httpx.AsyncClient, service: ArrService) -> list[QueueItem]:
    data = await _get(client, service, "queue", {"pageSize": "100"})
    records = data.get("records") if isinstance(data, dict) else data
    out: list[QueueItem] = []
    for r in _list(records, service):
        size, left = r.get("size"), r.get("sizeleft")
        progress = (
            round(1 - float(left) / float(size), 4)
            if isinstance(size, int | float) and isinstance(left, int | float) and size > 0
            else None
        )
        out.append(
            QueueItem(
                title=str(r.get("title") or ""),
                status=str(r.get("status") or ""),
                progress=progress,
                timeleft=r.get("timeleft") if isinstance(r.get("timeleft"), str) else None,
            )
        )
    return out


async def fetch_health(client: httpx.AsyncClient, service: ArrService) -> list[HealthIssue]:
    raw = _list(await _get(client, service, "health"), service)
    return [
        HealthIssue(
            level=str(r.get("type") or "warning").lower(),
            source=str(r.get("source") or ""),
            message=str(r.get("message") or ""),
        )
        for r in raw
    ]


def _inventory_item(raw: dict[str, Any]) -> InventoryItem:
    size = raw.get("sizeOnDisk")
    if size is None:
        stats = raw.get("statistics")
        size = stats.get("sizeOnDisk") if isinstance(stats, dict) else None
    tmdb, imdb, tvdb = raw.get("tmdbId"), raw.get("imdbId"), raw.get("tvdbId")
    tags = raw.get("tags")
    return InventoryItem(
        item_id=int(raw["id"]),
        title=str(raw.get("title") or ""),
        size_bytes=int(size) if isinstance(size, int | float) else 0,
        added=_dt(raw.get("added")),
        tags=tuple(t for t in tags if isinstance(t, int)) if isinstance(tags, list) else (),
        tmdb_id=tmdb if isinstance(tmdb, int) else None,
        imdb_id=imdb if isinstance(imdb, str) and imdb else None,
        tvdb_id=tvdb if isinstance(tvdb, int) else None,
    )


async def fetch_inventory(client: httpx.AsyncClient, service: ArrService) -> list[InventoryItem]:
    """Every movie (Radarr) or series (Sonarr) in the library with its size on disk."""
    raw = _list(
        await _get(client, service, "series" if service.kind == "sonarr" else "movie"), service
    )
    try:
        return [_inventory_item(r) for r in raw]
    except (KeyError, TypeError, ValueError):
        raise ArrFetchError(f"{service.kind} returned an unexpected inventory") from None


async def delete_item(client: httpx.AsyncClient, service: ArrService, item_id: int) -> None:
    """Remove a movie (Radarr) or series (Sonarr) with its files."""
    path = "series" if service.kind == "sonarr" else "movie"
    try:
        response = await client.delete(
            f"{service.url.rstrip('/')}/api/v3/{path}/{item_id}",
            params={"deleteFiles": "true", "addImportExclusion": "false"},
            headers={"X-Api-Key": service.api_key},
            timeout=TIMEOUT_SECONDS,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise ArrFetchError(
            f"{service.kind} delete failed: HTTP {exc.response.status_code}"
        ) from None
    except httpx.HTTPError as exc:
        raise ArrFetchError(f"{service.kind} delete failed: {type(exc).__name__}") from None


async def delete_season(
    client: httpx.AsyncClient, service: ArrService, series_id: int, season: int
) -> None:
    """Stop Sonarr monitoring one season (so it is not fetched again), then delete its files."""
    base = f"{service.url.rstrip('/')}/api/v3"
    headers = {"X-Api-Key": service.api_key}

    async def send(method: str, path: str, body: Any) -> None:
        try:
            response = await client.request(
                method, f"{base}/{path}", json=body, headers=headers, timeout=TIMEOUT_SECONDS
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise ArrFetchError(f"sonarr delete failed: HTTP {exc.response.status_code}") from None
        except httpx.HTTPError as exc:
            raise ArrFetchError(f"sonarr delete failed: {type(exc).__name__}") from None

    query = {"seriesId": str(series_id)}
    files = _list(await _get(client, service, "episodefile", query), service)
    file_ids = [f["id"] for f in files if f.get("seasonNumber") == season]
    if not file_ids:
        raise ArrFetchError("sonarr has no files for that season")
    episodes = _list(await _get(client, service, "episode", query), service)
    series = await _get(client, service, f"series/{series_id}")
    if not isinstance(series, dict):
        raise ArrFetchError("sonarr returned an unexpected response")
    for entry in series.get("seasons") or []:
        if entry.get("seasonNumber") == season:
            entry["monitored"] = False
    await send("PUT", f"series/{series_id}", series)
    episode_ids = [e["id"] for e in episodes if e.get("seasonNumber") == season]
    await send("PUT", "episode/monitor", {"episodeIds": episode_ids, "monitored": False})
    await send("DELETE", "episodefile/bulk", {"episodeFileIds": file_ids})


class StockpileDisabledError(ArrFetchError):
    """The rainy-day stockpile write setting is off."""


class StockpileRefusedError(ArrFetchError):
    """An undo was refused because the film already has a downloaded file."""


def _require_enabled(settings: Settings) -> None:
    if not settings.rainy_stockpile_enabled:
        raise StockpileDisabledError("rainy-day stockpile writes are disabled")


async def _send(
    client: httpx.AsyncClient,
    service: ArrService,
    method: str,
    path: str,
    body: dict[str, Any],
) -> Any:
    try:
        response = await client.request(
            method,
            f"{service.url.rstrip('/')}/api/v3/{path}",
            json=body,
            headers={"X-Api-Key": service.api_key},
            timeout=TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        return response.json() if response.content else None
    except httpx.HTTPStatusError as exc:
        raise ArrFetchError(
            f"{service.kind} {method.lower()} failed: HTTP {exc.response.status_code}"
        ) from None
    except (httpx.HTTPError, ValueError) as exc:
        raise ArrFetchError(
            f"{service.kind} {method.lower()} failed: {type(exc).__name__}"
        ) from None


async def lookup_movie(
    client: httpx.AsyncClient, service: ArrService, tmdb_id: int
) -> dict[str, Any] | None:
    """Radarr's own description of a film by TMDB id, or None when it knows no such film."""
    found = _list(await _get(client, service, "movie/lookup", {"term": f"tmdb:{tmdb_id}"}), service)
    return found[0] if found else None


async def fetch_quality_profiles(
    client: httpx.AsyncClient, service: ArrService
) -> list[dict[str, Any]]:
    return _list(await _get(client, service, "qualityprofile"), service)


async def fetch_root_folders(
    client: httpx.AsyncClient, service: ArrService
) -> list[dict[str, Any]]:
    return _list(await _get(client, service, "rootfolder"), service)


async def add_movie(
    client: httpx.AsyncClient,
    service: ArrService,
    settings: Settings,
    tmdb_id: int,
    *,
    search: bool = True,
) -> dict[str, Any]:
    """The stockpile's add: `request_movie`, but only while its write setting is on."""
    _require_enabled(settings)
    return await request_movie(client, service, settings, tmdb_id, search=search)


async def usual_profile(client: httpx.AsyncClient, service: ArrService) -> int:
    """The quality profile most films already use, else Radarr's first."""
    movies = _list(await _get(client, service, "movie"), service)
    used = Counter(m["qualityProfileId"] for m in movies if "qualityProfileId" in m)
    if used:
        return int(used.most_common(1)[0][0])
    return await _first_profile(client, service)


async def _first_profile(client: httpx.AsyncClient, service: ArrService) -> int:
    profiles = await fetch_quality_profiles(client, service)
    if not profiles:
        raise ArrFetchError(f"{service.kind} has no quality profile")
    return int(profiles[0]["id"])


async def request_movie(
    client: httpx.AsyncClient,
    service: ArrService,
    settings: Settings,
    tmdb_id: int,
    *,
    profile_id: int | None = None,
    search: bool = True,
) -> dict[str, Any]:
    """Add a film to Radarr (monitored, optionally searching at once). Returns Radarr's record.

    For a film the owner asked for by hand; automatic adds go through `add_movie`.
    """
    found = await lookup_movie(client, service, tmdb_id)
    if found is None:
        raise ArrFetchError(f"{service.kind} does not know tmdb {tmdb_id}")
    if profile_id is None:
        profile_id = settings.rainy_stockpile_quality_profile_id
    if profile_id is None:
        profile_id = await _first_profile(client, service)
    root = settings.rainy_stockpile_root_folder
    if root is None:
        folders = await fetch_root_folders(client, service)
        if not folders:
            raise ArrFetchError(f"{service.kind} has no root folder")
        root = str(folders[0]["path"])
    body = {
        "tmdbId": tmdb_id,
        "title": str(found.get("title") or ""),
        "qualityProfileId": profile_id,
        "rootFolderPath": root,
        "monitored": True,
        "addOptions": {"searchForMovie": search},
    }
    created = await _send(client, service, "POST", "movie", body)
    if not isinstance(created, dict):
        raise ArrFetchError(f"{service.kind} returned an unexpected response")
    return created


async def undo_add(
    client: httpx.AsyncClient, service: ArrService, settings: Settings, movie_id: int
) -> None:
    """Unmonitor and remove a film, but only while nothing was downloaded for it."""
    _require_enabled(settings)
    movie = await _get(client, service, f"movie/{movie_id}")
    if not isinstance(movie, dict):
        raise ArrFetchError(f"{service.kind} returned an unexpected response")
    size = movie.get("sizeOnDisk")
    if movie.get("hasFile") or (isinstance(size, int | float) and size > 0):
        raise StockpileRefusedError(f"{service.kind} film {movie_id} already has a file")
    await _send(client, service, "PUT", f"movie/{movie_id}", {**movie, "monitored": False})
    await delete_item(client, service, movie_id)


async def lookup_title(
    client: httpx.AsyncClient, service: ArrService, title: str, year: int | None
) -> dict[str, Any] | None:
    """Radarr's best match for a film by title (and year), or None. Read-only."""
    term = f"{title} {year}" if year else title
    found = _list(await _get(client, service, "movie/lookup", {"term": term}), service)
    return found[0] if found else None
