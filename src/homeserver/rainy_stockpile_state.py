"""Rainy-day stockpile: gather the inputs for the pure picker, and keep what was added.

`prepare` is cheap and synchronous (settings, weekday, disk guard, forecast, calendar, watchlist);
only when it passes does the API ask Radarr to resolve TMDB ids for a few watchlist titles. A GET
never writes anything: films are added only by `POST /stockpile/add` and recorded here so that
`undo` and the Hub data panel can find them again.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.fresh_air import ForecastHour, _forecast_hours
from homeserver.queries import _arr_disk_guard, _shelf_films, list_events
from homeserver.rainy_stockpile import (
    StockpileOffer,
    WatchlistFilm,
    build_offer,
    indoor_score,
    weekend_order,
)
from homeserver.sealed import free_evenings
from homeserver.sources.arr.client import (
    ArrFetchError,
    ArrService,
    StockpileRefusedError,
    add_movie,
    lookup_title,
    undo_add,
)
from homeserver.sources.whats_on.seen import SeenFilms
from homeserver.store.models import StockpileAddRow
from homeserver.store.repo import Repository

OFFER_WEEKDAYS = (3, 4)  # Thursday and Friday
QUIET_DAYS = 4  # no new offer this long after films were added
MAX_LOOKUPS = 6  # watchlist titles resolved against Radarr per offer


@dataclass(frozen=True)
class Prepared:
    hourly: list[ForecastHour]
    evenings: set[date]
    titles: list[tuple[str, int | None]]  # watchlist films not seen and not on the shelf
    shelf_tmdb: set[int]
    disk_free_gb: float | None
    tz: str


def radarr_service(settings: Settings) -> ArrService | None:
    if not settings.radarr_url or not settings.radarr_api_key:
        return None
    return ArrService("radarr", settings.radarr_url, settings.radarr_api_key.get_secret_value())


def _disk_free_gb(repo: Repository, settings: Settings) -> float | None:
    latest = repo.latest_record("server", "metrics")
    for disk in (latest.payload.get("disks") if latest else None) or []:
        total, used = disk.get("total_bytes"), disk.get("used_bytes")
        if disk.get("path") == settings.arr_media_path and total and used is not None:
            return float(total - used) / 1024**3
    return None


def latest_batch(repo: Repository) -> list[StockpileAddRow]:
    last = repo.session.query(StockpileAddRow).order_by(StockpileAddRow.id.desc()).first()
    if last is None:
        return []
    rows = (
        repo.session.query(StockpileAddRow).filter_by(batch=last.batch).order_by(StockpileAddRow.id)
    )
    return list(rows)


def pending_undo(repo: Repository) -> list[StockpileAddRow]:
    """Films of the latest batch that can still be undone."""
    return [r for r in latest_batch(repo) if r.status == "added"]


def prepare(repo: Repository, settings: Settings, clock: Clock) -> Prepared | None:
    """The offer's inputs, or None when nothing may be offered right now."""
    if not settings.rainy_stockpile_enabled or radarr_service(settings) is None:
        return None
    now = clock.now()
    tz = ZoneInfo(settings.timezone)
    today = now.astimezone(tz).date()
    if today.weekday() not in OFFER_WEEKDAYS:
        return None
    batch = latest_batch(repo)
    if batch and now - batch[0].added_at < timedelta(days=QUIET_DAYS):
        return None
    if _arr_disk_guard(repo, settings, now) is not None:
        return None
    snapshot = list_events(repo, settings, clock)
    if snapshot is None or snapshot.stale:
        return None
    evenings = {s.start.date() for s in free_evenings(snapshot.events, today, tz=tz)}
    hourly = _forecast_hours(repo, now, include_later=True)
    if not indoor_score(hourly, evenings, settings.timezone).is_indoor_weekend:
        return None
    shelf = _shelf_films(repo)
    on_shelf = SeenFilms((t, y) for t, y, _ in shelf)
    seen = SeenFilms(
        (w.payload["title"], w.payload.get("year"))
        for w in repo.list_records("letterboxd", "film_watch")
    )
    shelf_tmdb = {
        int(r.payload["tmdb_id"])
        for kind in (("arr", "inventory"), ("jellyfin", "film"))
        for r in repo.list_records(*kind)
        if isinstance(r.payload.get("tmdb_id"), int)
    } | {r.tmdb_id for r in repo.session.query(StockpileAddRow).filter_by(status="added")}
    by_id = {r.external_id: r for r in repo.list_records("letterboxd", "film_watchlist")}
    watchlist = [by_id[i] for i in weekend_order(list(by_id), today)]
    titles = [
        (p["title"], p.get("year"))
        for p in (r.payload for r in watchlist)
        if not seen.seen(p["title"], p.get("year")) and not on_shelf.seen(p["title"], p.get("year"))
    ]
    return Prepared(
        hourly, evenings, titles, shelf_tmdb, _disk_free_gb(repo, settings), settings.timezone
    )


async def offer_for(
    prep: Prepared | None, client: httpx.AsyncClient, service: ArrService
) -> StockpileOffer | None:
    """Resolve TMDB ids for the first watchlist titles and run the pure picker."""
    if prep is None:
        return None
    films: list[WatchlistFilm] = []
    try:
        for title, year in prep.titles:
            if len(films) >= MAX_LOOKUPS:
                break
            found = await lookup_title(client, service, title, year)
            tmdb = found.get("tmdbId") if found is not None else None
            if (
                found is None or not isinstance(tmdb, int) or found.get("id")
            ):  # unknown, or already in Radarr
                continue
            films.append(WatchlistFilm(tmdb, title))
    except ArrFetchError:
        return None
    return build_offer(
        prep.hourly,
        prep.evenings,
        films,
        prep.shelf_tmdb,
        set(),
        prep.disk_free_gb,
        prep.tz,
    )


async def add_offer(
    repo: Repository,
    settings: Settings,
    client: httpx.AsyncClient,
    service: ArrService,
    offer: StockpileOffer,
    now: datetime,
    tz: ZoneInfo,
) -> list[StockpileAddRow]:
    """Add every offered film to Radarr and record it. Caller commits."""
    batch = now.astimezone(tz).date().isoformat()
    rows: list[StockpileAddRow] = []
    for film in offer.films:
        created = await add_movie(client, service, settings, film.tmdb_id)
        row = StockpileAddRow(
            batch=batch,
            tmdb_id=film.tmdb_id,
            radarr_id=int(created["id"]),
            title=film.title,
            size_gb=film.size_gb,
            status="added",
            added_at=now,
        )
        repo.session.add(row)
        repo.session.flush()  # a failure on a later film leaves earlier ones recorded
        rows.append(row)
    return rows


async def undo_batch(
    repo: Repository,
    settings: Settings,
    client: httpx.AsyncClient,
    service: ArrService,
    now: datetime,
) -> dict[str, list[str]]:
    """Remove the latest batch's films that are still not downloaded; downloaded ones stay."""
    undone: list[str] = []
    kept: list[str] = []
    for row in pending_undo(repo):
        try:
            await undo_add(client, service, settings, row.radarr_id)
        except StockpileRefusedError:
            row.status = "kept"
            kept.append(row.title)
        else:
            row.status = "undone"
            undone.append(row.title)
        row.resolved_at = now
    return {"undone": undone, "kept": kept}


def added_body(rows: list[StockpileAddRow]) -> list[dict[str, Any]]:
    return [
        {"id": r.id, "tmdb_id": r.tmdb_id, "title": r.title, "size_gb": round(r.size_gb, 1)}
        for r in rows
    ]
