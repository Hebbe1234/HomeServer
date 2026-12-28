from dataclasses import asdict
from datetime import UTC, datetime

import httpx

from homeserver.sources.base import Record
from homeserver.sources.jellyfin.client import (
    TIMEOUT_SECONDS,
    fetch_media,
    fetch_movies,
    fetch_storage,
)


class JellyfinSource:
    """One `film` record per shelf movie and one `media` record per film or series, keyed by
    Jellyfin id (idempotent re-runs), plus one `storage` snapshot of what takes up disk space."""

    name = "jellyfin"

    def __init__(
        self, base_url: str, api_key: str, interval_minutes: int, max_age_minutes: int
    ) -> None:
        self._base_url = base_url
        self._api_key = api_key
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes

    async def fetch(self) -> list[Record]:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            movies = await fetch_movies(client, self._base_url, self._api_key)
            media = await fetch_media(client, self._base_url, self._api_key)
            stored = await fetch_storage(client, self._base_url, self._api_key)
        films = [
            Record(
                source=self.name,
                kind="film",
                external_id=f"jellyfin:{m.item_id}",
                payload={
                    "title": m.title,
                    "year": m.year,
                    "tmdb_id": m.tmdb_id,
                    "imdb_id": m.imdb_id,
                    "played": m.played,
                    "last_played": m.last_played.isoformat() if m.last_played else None,
                },
                observed_at=m.added or datetime(1970, 1, 1, tzinfo=UTC),
            )
            for m in movies
        ]
        records: list[Record] = list(films)
        for m in media:
            records.append(
                Record(
                    source=self.name,
                    kind="media",
                    external_id=f"jellyfin-media:{m.item_id}",
                    payload={
                        "kind": m.kind,
                        "title": m.title,
                        "year": m.year,
                        "genres": m.genres,
                        "overview": m.overview,
                        "runtime_min": m.runtime_min,
                        "rating": m.rating,
                        "official_rating": m.official_rating,
                        "has_poster": m.has_poster,
                        "tmdb_id": m.tmdb_id,
                        "added": m.added.isoformat() if m.added else None,
                    },
                    observed_at=m.added or datetime(1970, 1, 1, tzinfo=UTC),
                )
            )
        # One snapshot, replaced on every run, so a removed title drops out of it.
        items = []
        for s in stored:
            row = asdict(s)
            row["id"] = row.pop("item_id")
            items.append(row)
        records.append(
            Record(
                source=self.name,
                kind="storage",
                external_id="jellyfin-storage",
                payload={"items": items},
                observed_at=datetime.now(UTC),
            )
        )
        return records
