"""Nightly streaming radar: which watchlist films are on a service the owner pays for.

One `film_streaming` record per watchlist film (external_id = Letterboxd URI) with the Danish
subscription and free provider set (data from JustWatch via TMDB) and `available_since`: the first
day the film was in the owner's set. It is kept while the film stays in the set and cleared when it
leaves.
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from homeserver.sources.base import Record
from homeserver.sources.letterboxd.import_csv import WatchlistEntry
from homeserver.sources.streaming.client import (
    Provider,
    TmdbFetchError,
    TmdbMovie,
    fetch_dk_providers,
    fetch_genre_names,
    fetch_titles,
    search_movies,
)
from homeserver.sources.streaming.links import (
    DISNEY,
    FILMSTRIBEN,
    fetch_disney_links,
    fetch_filmstriben_index,
    slug,
)
from homeserver.sources.streaming.matcher import match_watchlist

SOURCE = "streaming"
KIND = "film_streaming"
TIMEOUT_SECONDS = 20.0
REQUEST_PAUSE_SECONDS = 0.3  # polite: a few requests a second at most
FREE_SERVICE_NAMES = ("drtv", "tv 2 play", "filmstriben")

Searcher = Callable[[str], Awaitable[list[TmdbMovie]]]
ProviderFetcher = Callable[[int], Awaitable[list[Provider]]]
GenreFetcher = Callable[[int], Awaitable[list[str]]]
IndexFetcher = Callable[[], Awaitable[dict[str, str]]]
DisneyFetcher = Callable[[list[int]], Awaitable[dict[int, str]]]
TitleFetcher = Callable[[int], Awaitable[list[str]]]


def is_free_service(name: str) -> bool:
    lowered = name.casefold()
    return any(free in lowered for free in FREE_SERVICE_NAMES)


class StreamingSource:
    name = SOURCE

    def __init__(
        self,
        api_key: str,
        my_ids: frozenset[int],
        free_services: bool,
        read_watchlist: Callable[[], list[WatchlistEntry]],
        read_previous: Callable[[], dict[str, dict[str, Any]]],
        interval_minutes: int,
        max_age_minutes: int,
        *,
        tz: ZoneInfo | None = None,
        search: Searcher | None = None,
        providers: ProviderFetcher | None = None,
        genres: GenreFetcher | None = None,
        filmstriben: IndexFetcher | None = None,
        disney: DisneyFetcher | None = None,
        titles: TitleFetcher | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._api_key = api_key
        self._my_ids = my_ids
        self._free = free_services
        self._read_watchlist = read_watchlist
        self._read_previous = read_previous
        self._tz = tz or ZoneInfo("UTC")
        self._search = search
        self._providers = providers
        self._genres = genres
        self._filmstriben = filmstriben
        self._disney = disney
        self._titles = titles
        self._now = now
        self._sleep = sleep
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes

    def _mine(self, providers: list[Provider]) -> list[Provider]:
        return [
            p
            for p in providers
            if p.provider_id in self._my_ids or (self._free and is_free_service(p.name))
        ]

    async def fetch(self) -> list[Record]:
        entries = self._read_watchlist()
        if not entries:
            return []
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            search = self._search or (lambda t: search_movies(client, self._api_key, t))
            providers = self._providers or (lambda i: fetch_dk_providers(client, self._api_key, i))
            genres = self._genres or (lambda i: fetch_genre_names(client, self._api_key, i))
            records = await self._build(entries, search, providers, genres)
            await self._add_links(
                records,
                self._filmstriben or (lambda: fetch_filmstriben_index(client)),
                self._disney or (lambda ids: fetch_disney_links(client, ids)),
                self._titles or (lambda i: fetch_titles(client, self._api_key, i)),
            )
            return records

    async def _build(
        self,
        entries: list[WatchlistEntry],
        search: Searcher,
        providers: ProviderFetcher,
        genres: GenreFetcher,
    ) -> list[Record]:
        previous = self._read_previous()
        observed_at = self._now()
        today = observed_at.astimezone(self._tz).date()
        cached = {
            e.uri: int(previous[e.uri]["tmdb_id"])
            for e in entries
            if previous.get(e.uri, {}).get("tmdb_id") is not None
        }
        todo = [e for e in entries if e.uri not in cached]

        async def paced_search(title: str) -> list[TmdbMovie]:
            await self._sleep(REQUEST_PAUSE_SECONDS)
            return await search(title)

        matched = await match_watchlist(todo, paced_search)
        ids = {**cached, **matched.matched}
        records: list[Record] = []
        for e in entries:
            tmdb_id = ids.get(e.uri)
            found: list[Provider] = []
            if tmdb_id is not None:
                await self._sleep(REQUEST_PAUSE_SECONDS)
                try:
                    found = await providers(tmdb_id)
                except TmdbFetchError:
                    continue  # keep yesterday's state rather than clearing it on a blip
            since = self._since(previous.get(e.uri), found, today)
            names = previous.get(e.uri, {}).get("genres")
            if names is None and tmdb_id is not None:
                await self._sleep(REQUEST_PAUSE_SECONDS)
                try:
                    names = await genres(tmdb_id)
                except TmdbFetchError:
                    names = None  # asked again next time
            records.append(
                Record(
                    source=SOURCE,
                    kind=KIND,
                    external_id=e.uri,
                    payload={
                        "title": e.title,
                        "year": e.year,
                        "tmdb_id": tmdb_id,
                        "providers": [{"id": p.provider_id, "name": p.name} for p in found],
                        "my_services": [p.name for p in self._mine(found)],
                        "available_since": since.isoformat() if since else None,
                        **({"genres": names} if names is not None else {}),
                    },
                    observed_at=observed_at,
                )
            )
        return records

    async def _add_links(
        self,
        records: list[Record],
        filmstriben: IndexFetcher,
        disney: DisneyFetcher,
        titles: TitleFetcher,
    ) -> None:
        """Set `links` (service to film page); a failed lookup keeps the previous link."""
        previous = self._read_previous()
        for r in records:
            old = previous.get(r.external_id, {}).get("links", {})
            r.payload["links"] = {s: u for s, u in old.items() if s in r.payload["my_services"]}
        wanted = [r for r in records if DISNEY in r.payload["my_services"]]
        if wanted:
            try:
                found = await disney([r.payload["tmdb_id"] for r in wanted])
            except TmdbFetchError:
                found = {}
            for r in wanted:
                if url := found.get(r.payload["tmdb_id"]):
                    r.payload["links"][DISNEY] = url
        wanted = [r for r in records if FILMSTRIBEN in r.payload["my_services"]]
        if not wanted:
            return
        try:
            index = await filmstriben()
        except TmdbFetchError:
            return
        for r in wanted:
            url = index.get(slug(r.payload["title"]))
            if url is None:
                await self._sleep(REQUEST_PAUSE_SECONDS)
                try:
                    names = await titles(r.payload["tmdb_id"])
                except TmdbFetchError:
                    continue
                url = next((index[slug(n)] for n in names if slug(n) in index), None)
            if url:
                r.payload["links"][FILMSTRIBEN] = url
            else:
                r.payload["links"].pop(FILMSTRIBEN, None)

    def _since(
        self, previous: dict[str, Any] | None, found: list[Provider], today: date
    ) -> date | None:
        if not self._mine(found):
            return None
        kept = (previous or {}).get("available_since")
        return date.fromisoformat(kept) if kept else today
