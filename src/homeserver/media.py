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


@dataclass(frozen=True)
class MediaDisk:
    total_bytes: int
    used_bytes: int
    free_bytes: int


@dataclass(frozen=True)
class MediaStorageResult:
    items: list[dict[str, Any]]  # biggest first
    movies_bytes: int
    series_bytes: int
    disk: MediaDisk | None  # None until the server source has measured it
    as_of: datetime
    stale: bool


def _on_disk(
    repo: Repository, stored: list[dict[str, Any]], snapshot_at: datetime, now: datetime
) -> list[dict[str, Any]]:
    """The snapshot without what was deleted here since it was taken, or within a day (Jellyfin
    can take a while to notice). After that Jellyfin is the truth again."""
    gone = repo.removed_media(min(snapshot_at, now - timedelta(days=1)))
    out: list[dict[str, Any]] = []
    for item in stored:
        item_id = str(item["id"])
        if (item_id, -1) in gone:
            continue
        seasons = item.get("seasons") or []
        kept = [s for s in seasons if (item_id, s["number"]) not in gone]
        if len(kept) < len(seasons):
            if not kept:
                continue
            freed = sum(int(s["size_bytes"]) for s in seasons if s not in kept)
            item = {**item, "seasons": kept, "size_bytes": int(item["size_bytes"]) - freed}
        out.append(item)
    return out


def _with_marks(item: dict[str, Any], marked: set[tuple[str, int]]) -> dict[str, Any]:
    item_id = str(item["id"])
    seasons = [{**s, "marked": (item_id, s["number"]) in marked} for s in item.get("seasons") or []]
    return {**item, "seasons": seasons, "marked": (item_id, -1) in marked}


def _disk(repo: Repository, settings: Settings) -> MediaDisk | None:
    """The media volume as the server source last measured it, else the root filesystem."""
    latest = repo.latest_record("server", "metrics")
    disks = {d.get("path"): d for d in (latest.payload.get("disks") or [])} if latest else {}
    for path in (settings.arr_media_path, "/"):
        d = disks.get(path) or {}
        total, used, free = (_int(d.get(k)) for k in ("total_bytes", "used_bytes", "free_bytes"))
        if total and used is not None and free is not None:
            return MediaDisk(total, used, free)
    return None


def get_media_storage(
    repo: Repository, settings: Settings, clock: Clock
) -> MediaStorageResult | None:
    """How much each film and series takes; None until Jellyfin's files have been read."""
    record = repo.latest_record("jellyfin", "storage")
    if record is None:
        return None
    marked = repo.marked_media()
    stored = _on_disk(repo, record.payload.get("items") or [], record.observed_at, clock.now())
    items = sorted(
        (_with_marks(i, marked) for i in stored),
        key=lambda i: (-int(i["size_bytes"]), str(i["title"]).casefold()),
    )
    totals = {"movie": 0, "series": 0}
    for i in items:
        totals[str(i["kind"])] += int(i["size_bytes"])
    as_of = record.observed_at.astimezone(UTC)
    return MediaStorageResult(
        items=items,
        movies_bytes=totals["movie"],
        series_bytes=totals["series"],
        disk=_disk(repo, settings),
        as_of=as_of,
        stale=clock.now() - as_of > timedelta(minutes=settings.jellyfin_max_age_minutes),
    )


def get_media_shelves(
    repo: Repository, settings: Settings, clock: Clock
) -> MediaShelvesResult | None:
    """Hero, recently added and genre shelves; None when no media was stored yet."""
    records = repo.list_records("jellyfin", "media")
    if not records:
        return None
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    items = [_item(r.external_id, r.payload) for r in records]
    # `media` records are never deleted; the storage snapshot knows what is still on disk.
    snapshot = repo.latest_record("jellyfin", "storage")
    if snapshot is not None:
        stored = snapshot.payload.get("items") or []
        ids = {str(i["id"]) for i in _on_disk(repo, stored, snapshot.observed_at, clock.now())}
        items = [i for i in items if i.id in ids]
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
