"""Contrarian pick job: once a month (first run of the month, idempotent) pick one film from a
cell of films the owner never watches, but only one they can start tonight: in the Jellyfin
library or on one of their streaming services. Errors are logged by type only (no API key)."""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from homeserver.contrarian import (
    REGION_LANGUAGES,
    Candidate,
    Cell,
    Floors,
    HistoryFilm,
    cell_years,
    score_candidates,
    unseen_regions,
)
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.sources.streaming.client import (
    Provider,
    TmdbFetchError,
    discover_movies,
    fetch_dk_providers,
    fetch_movie_meta,
)
from homeserver.sources.streaming.source import KIND as STREAMING_KIND
from homeserver.sources.streaming.source import SOURCE as STREAMING_SOURCE
from homeserver.sources.streaming.source import is_free_service
from homeserver.store.db import OpenRepo
from homeserver.store.models import ContrarianPickRow
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

MAX_CELLS = 6  # cells tried per month, rarest first
MAX_CHECKED = 20  # candidates per cell whose availability is looked up
BACKOFF_AFTER = 3  # not_for_me verdicts in a row
TIMEOUT_SECONDS = 20.0


@dataclass(frozen=True)
class Ports:
    discover: Callable[[Cell], Awaitable[list[Candidate]]]
    history_meta: Callable[[int], Awaitable[HistoryFilm | None]]  # genres + language of a film
    providers: Callable[[int], Awaitable[list[Provider]]]


def _no_pick(month: str, now: datetime, reason: str) -> ContrarianPickRow:
    return ContrarianPickRow(month=month, available_on="none", skip_reason=reason, created_at=now)


def _backed_off(repo: Repository) -> bool:
    """Three `not_for_me` picks in a row, counting only rows newer than the last no-pick row."""
    streak = 0
    for row in repo.contrarian_recent(BACKOFF_AFTER + 6):
        if row.tmdb_id is None or row.verdict != "not_for_me":
            break
        streak += 1
    return streak >= BACKOFF_AFTER


def _history(repo: Repository) -> tuple[list[tuple[int | None, int | None]], set[int]]:
    films: list[tuple[int | None, int | None]] = []
    seen: set[int] = set()
    for r in repo.list_records("letterboxd", "film_watch"):
        tmdb = r.payload.get("tmdb_id")
        year = r.payload.get("year")
        films.append((int(tmdb) if tmdb else None, int(year) if year else None))
        if tmdb:
            seen.add(int(tmdb))
    return films, seen


async def run_contrarian(
    repo: Repository, settings: Settings, clock: Clock, ports: Ports
) -> ContrarianPickRow | None:
    now = clock.now()
    month = now.astimezone(ZoneInfo(settings.timezone)).strftime("%Y-%m")
    if repo.contrarian_for_month(month) is not None:
        return None
    if _backed_off(repo):
        row = repo.add_contrarian(_no_pick(month, now, "backoff"))
        repo.session.commit()
        return row

    films, logged = _history(repo)
    history: list[HistoryFilm] = []
    for tmdb, year in films:
        meta = await ports.history_meta(tmdb) if tmdb else None
        if meta is not None:
            history.append(HistoryFilm(year, meta.genre_ids, meta.original_language))
        else:
            history.append(HistoryFilm(year))
    excluded = logged | {
        int(r.payload["tmdb_id"])
        for r in repo.list_records(STREAMING_SOURCE, STREAMING_KIND)
        if r.payload.get("tmdb_id")
    }
    jellyfin = {
        int(r.payload["tmdb_id"])
        for r in repo.list_records("jellyfin", "film")
        if r.payload.get("tmdb_id")
    }
    mine = settings.streaming_my_service_ids
    floors = Floors(excluded_ids=frozenset(excluded))

    def on_my_service(found: list[Provider]) -> bool:
        return any(
            p.provider_id in mine or (settings.streaming_free_services and is_free_service(p.name))
            for p in found
        )

    for cell in unseen_regions(history)[:MAX_CELLS]:
        found = await ports.discover(cell)
        ranked = sorted(
            (c for c in found if c.tmdb_id not in excluded),
            key=lambda c: (-c.vote_average, c.tmdb_id),
        )[:MAX_CHECKED]
        available: list[Candidate] = []
        where: dict[int, str] = {}
        for c in ranked:
            if c.tmdb_id in jellyfin:
                where[c.tmdb_id] = "jellyfin"
            elif on_my_service(await ports.providers(c.tmdb_id)):
                where[c.tmdb_id] = "streaming"
            else:
                continue
            available.append(c)
        pick = score_candidates([cell], available, floors)
        if pick is not None:
            c = pick.candidate
            row = repo.add_contrarian(
                ContrarianPickRow(
                    month=month,
                    tmdb_id=c.tmdb_id,
                    title=c.title,
                    year=c.year,
                    poster_path=c.poster_path,
                    reason=pick.reason,
                    available_on=where[c.tmdb_id],
                    created_at=now,
                )
            )
            repo.session.commit()
            return row
    row = repo.add_contrarian(_no_pick(month, now, "nothing_available"))
    repo.session.commit()
    return row


def tmdb_ports(api_key: str, client: httpx.AsyncClient) -> Ports:
    async def discover(cell: Cell) -> list[Candidate]:
        year_from, year_to = cell_years(cell)
        languages = REGION_LANGUAGES.get(cell.key, ()) if cell.kind == "region" else ()
        if cell.kind == "region" and not languages:
            return []  # "other" cannot be expressed as a language list
        movies = await discover_movies(
            client,
            api_key,
            genre_id=int(cell.key) if cell.kind == "genre" else None,
            original_languages=languages,
            year_from=year_from,
            year_to=year_to,
            min_vote_average=Floors.min_vote_average,
            min_votes=Floors.min_votes,
            max_runtime=Floors.max_runtime,
        )
        return [
            Candidate(
                m.tmdb_id,
                m.title,
                m.year,
                m.genre_ids,
                m.original_language,
                m.vote_average,
                m.vote_count,
                m.poster_path,
            )
            for m in movies
        ]

    async def history_meta(tmdb_id: int) -> HistoryFilm | None:
        meta = await fetch_movie_meta(client, api_key, tmdb_id)
        return HistoryFilm(None, meta[0], meta[1]) if meta else None

    async def providers(tmdb_id: int) -> list[Provider]:
        return await fetch_dk_providers(client, api_key, tmdb_id)

    return Ports(discover, history_meta, providers)


def make_contrarian_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    async def job() -> None:
        if settings.tmdb_api_key is None:
            return
        try:
            with open_repo() as repo:
                month = clock.now().astimezone(ZoneInfo(settings.timezone)).strftime("%Y-%m")
                if repo.contrarian_for_month(month) is not None:
                    return
                async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
                    ports = tmdb_ports(settings.tmdb_api_key.get_secret_value(), client)
                    await run_contrarian(repo, settings, clock, ports)
        except (TmdbFetchError, httpx.HTTPError) as exc:
            logger.error("contrarian pick failed (%s); will retry tomorrow", type(exc).__name__)
        except Exception as exc:
            logger.error("contrarian pick failed (%s)", type(exc).__name__)

    return job


def current_pick(repo: Repository, settings: Settings, clock: Clock) -> ContrarianPickRow | None:
    """This month's pick, or None when there is none (nothing available, back-off, not run)."""
    month = clock.now().astimezone(ZoneInfo(settings.timezone)).strftime("%Y-%m")
    row = repo.contrarian_for_month(month)
    return row if row is not None and row.tmdb_id is not None else None
