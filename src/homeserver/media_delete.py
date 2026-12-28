"""Delete marked films and series through Radarr and Sonarr, files and all.

Deleting cannot be undone, so a Jellyfin title is matched to Radarr/Sonarr only by TMDB, TVDB or
IMDb id (never by name), looked up live, and only when exactly one entry matches.
"""

from dataclasses import dataclass

import httpx

from homeserver.core.config import Settings
from homeserver.sources.arr.client import (
    ArrFetchError,
    ArrService,
    InventoryItem,
    arr_service,
    delete_item,
    delete_season,
    fetch_inventory,
)
from homeserver.sources.jellyfin.client import JellyfinFetchError, fetch_provider_ids


@dataclass(frozen=True)
class Outcome:
    item_id: str
    season: int = -1  # -1: the whole title
    arr_key: str | None = None  # "radarr:12" once deleted
    error: str | None = None


def match(ids: dict[str, str], kind: str, inventory: list[InventoryItem]) -> InventoryItem | None:
    """The one entry sharing an id with the Jellyfin title, trying the most reliable id first."""
    order = ("Tvdb", "Tmdb", "Imdb") if kind == "series" else ("Tmdb", "Imdb")
    fields = {"Tvdb": "tvdb_id", "Tmdb": "tmdb_id", "Imdb": "imdb_id"}
    for provider in order:
        wanted = ids.get(provider)
        if not wanted:
            continue
        found = [i for i in inventory if str(getattr(i, fields[provider]) or "") == wanted]
        if found:
            return found[0] if len(found) == 1 else None
    return None


async def delete_titles(settings: Settings, titles: list[tuple[str, str, int]]) -> list[Outcome]:
    """Delete each (Jellyfin id, kind, season or -1 for all). One failure never stops the rest.

    Raises JellyfinFetchError when Jellyfin cannot be read; nothing is deleted then.
    """
    if not settings.jellyfin_url or settings.jellyfin_api_key is None:
        raise JellyfinFetchError("jellyfin is not configured")
    outcomes: list[Outcome] = []
    async with httpx.AsyncClient() as client:
        ids = await fetch_provider_ids(
            client,
            settings.jellyfin_url,
            settings.jellyfin_api_key.get_secret_value(),
            list(dict.fromkeys(item_id for item_id, _, _ in titles)),
        )
    inventories: dict[str, tuple[ArrService, list[InventoryItem]] | str] = {}
    async with httpx.AsyncClient() as client:
        for item_id, kind, season in titles:
            name = "Sonarr" if kind == "series" else "Radarr"
            if name not in inventories:
                service = arr_service(settings, name.lower())
                if service is None:
                    inventories[name] = f"{name} is not set up"
                else:
                    try:
                        inventories[name] = (service, await fetch_inventory(client, service))
                    except ArrFetchError:
                        inventories[name] = f"{name} could not be read"
            entry = inventories[name]
            if isinstance(entry, str):
                outcomes.append(Outcome(item_id, season, error=entry))
                continue
            service, inventory = entry
            found = match(ids.get(item_id, {}), kind, inventory)
            if found is None:
                outcomes.append(Outcome(item_id, season, error=f"not found in {name}"))
                continue
            try:
                if season == -1:
                    await delete_item(client, service, found.item_id)
                else:
                    await delete_season(client, service, found.item_id, season)
            except ArrFetchError:
                outcomes.append(Outcome(item_id, season, error=f"{name} could not delete it"))
                continue
            outcomes.append(Outcome(item_id, season, arr_key=f"{service.kind}:{found.item_id}"))
    return outcomes
