"""Read side of the media page: shelves built from the Jellyfin `media` records."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.repo import Repository

MEDIA_ID_PREFIX = "jellyfin-media:"
RECENT_COUNT = 20
GENRE_MIN_ITEMS = 3
GENRE_MAX_ITEMS = 12


@dataclass(frozen=True)
class MediaItem:
    id: str
    kind: str
    title: str
    year: int | None
    genres: list[str]
    overview: str | None
    runtime_min: int | None
    rating: float | None
    official_rating: str | None
    has_poster: bool
    added: datetime | None


@dataclass(frozen=True)
class GenreShelf:
    genre: str
    items: list[MediaItem]


@dataclass(frozen=True)
class MediaShelvesResult:
    hero: MediaItem | None
    recent: list[MediaItem]
    genres: list[GenreShelf]
    items: list[MediaItem]
    total: int
    as_of: datetime
    stale: bool


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _item(external_id: str, p: dict[str, Any]) -> MediaItem:
    added = p.get("added")
    genres = p.get("genres")
    rating = p.get("rating")
    return MediaItem(
        id=external_id.removeprefix(MEDIA_ID_PREFIX),
        kind=str(p.get("kind") or "movie"),
        title=str(p.get("title") or ""),
        year=_int(p.get("year")),
        genres=[str(g) for g in genres] if isinstance(genres, list) else [],
        overview=str(p["overview"]) if p.get("overview") else None,
        runtime_min=_int(p.get("runtime_min")),
        rating=float(rating) if isinstance(rating, int | float) else None,
        official_rating=str(p["official_rating"]) if p.get("official_rating") else None,
        has_poster=bool(p.get("has_poster")),
        added=datetime.fromisoformat(added) if isinstance(added, str) else None,
    )


def list_media(repo: Repository) -> list[MediaItem]:
    return [_item(r.external_id, r.payload) for r in repo.list_records("jellyfin", "media")]


def get_media_shelves(
    repo: Repository, settings: Settings, clock: Clock
) -> MediaShelvesResult | None:
    """Hero, recently added and genre shelves; None when no media was stored yet."""
    records = repo.list_records("jellyfin", "media")
    if not records:
        return None
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    items = [_item(r.external_id, r.payload) for r in records]
    newest = sorted(items, key=lambda i: (i.added or epoch, i.title), reverse=True)
    hero = next((i for i in newest if i.has_poster and i.overview), None)
    by_genre: dict[str, list[MediaItem]] = {}
    for i in items:
        for g in dict.fromkeys(i.genres):
            by_genre.setdefault(g, []).append(i)
    genres = [
        GenreShelf(g, sorted(v, key=lambda i: i.title.casefold())[:GENRE_MAX_ITEMS])
        for g, v in sorted(by_genre.items())
        if len(v) >= GENRE_MIN_ITEMS
    ]
    status = repo.get_status("jellyfin")
    as_of = (
        status.last_success
        if status is not None and status.last_success is not None
        else max(r.observed_at for r in records)
    ).astimezone(UTC)
    return MediaShelvesResult(
        hero=hero,
        recent=newest[:RECENT_COUNT],
        genres=genres,
        items=sorted(items, key=lambda i: i.title.casefold()),
        total=len(items),
        as_of=as_of,
        stale=clock.now() - as_of > timedelta(minutes=settings.jellyfin_max_age_minutes),
    )
