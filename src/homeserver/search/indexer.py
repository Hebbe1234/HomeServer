"""Search indexer: one projection per source turns stored records into search documents.

`reindex` rebuilds the index rows of the chosen sources from the records, so it is idempotent and
drops rows whose record is gone. Modelled on the lifelog timeline adapters (timeline.py): only
titles and short text leave a projection, never raw payloads.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from homeserver.core.config import Settings
from homeserver.history import completions_from_snapshots
from homeserver.queries import DEDUP_WINDOW
from homeserver.sources.obsidian.parser import Note
from homeserver.store.db import OpenRepo
from homeserver.store.repo import Repository, SearchDoc

logger = logging.getLogger(__name__)

Projection = Callable[[Repository, ZoneInfo], Iterable[SearchDoc]]


def _local_day(at: datetime, tz: ZoneInfo) -> date:
    return at.astimezone(tz).date()


def todoist_projection(repo: Repository, tz: ZoneInfo) -> Iterable[SearchDoc]:
    """Active tasks of the latest snapshot plus the completed history (recorded and derived)."""
    latest = repo.latest_record("todoist", "task_snapshot")
    if latest is not None:
        for t in latest.payload["tasks"]:
            due = str(t["due"])[:10] if t.get("due") else None
            yield SearchDoc(
                ref=f"task:{t['id']}",
                title=str(t.get("content") or ""),
                body=" ".join(str(x) for x in t.get("labels", [])),
                day=date.fromisoformat(due) if due else None,
            )
    done: list[tuple[str, datetime, str, list[str]]] = []
    seen: dict[str, list[datetime]] = {}
    for r in repo.list_records("todoist", "task_completed"):
        task_id = str(r.payload["id"])
        done.append((task_id, r.observed_at, str(r.payload.get("content") or ""), []))
        seen.setdefault(task_id, []).append(r.observed_at)
    snapshots = [
        (r.observed_at, list(r.payload["tasks"]))
        for r in repo.list_records("todoist", "task_snapshot")
    ]
    for c in completions_from_snapshots(snapshots):
        if not any(abs(c.completed_at - at) <= DEDUP_WINDOW for at in seen.get(c.task_id, [])):
            done.append((c.task_id, c.completed_at, c.content, c.labels))
    for task_id, at, content, labels in done:
        yield SearchDoc(
            ref=f"done:{task_id}:{int(at.astimezone(UTC).timestamp())}",
            title=content or "Task completed",
            body=" ".join(["completed", *labels]),
            day=_local_day(at, tz),
        )


def calendar_projection(repo: Repository, tz: ZoneInfo) -> Iterable[SearchDoc]:
    """Past occurrences (backfilled history) and the events of the latest snapshot."""
    payloads: list[dict[str, object]] = [
        r.payload for r in repo.list_records("gcal", "event_history")
    ]
    latest = repo.latest_record("gcal", "event_snapshot")
    if latest is not None:
        payloads.extend(latest.payload["events"])
    emitted: set[str] = set()
    for e in payloads:
        start = str(e["start"])
        ref = f"{e['id']}@{start}"
        if ref in emitted:
            continue
        emitted.add(ref)
        if e.get("all_day"):
            day, when = date.fromisoformat(start[:10]), "all day"
        else:
            moment = datetime.fromisoformat(start)
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=UTC)
            local = moment.astimezone(tz)
            day, when = local.date(), f"{local:%H:%M}"
        yield SearchDoc(ref=ref, title=str(e.get("summary") or ""), body=when, day=day)


def _short(text: object, limit: int = 200) -> str:
    one_line = " ".join(str(text or "").split())
    return one_line if len(one_line) <= limit else one_line[: limit - 1] + "…"


def library_projection(repo: Repository, tz: ZoneInfo) -> Iterable[SearchDoc]:
    """Loans of the last year of snapshots (by loan date) and the latest reservations."""
    since = datetime.now(UTC) - timedelta(days=365)
    loans: dict[str, dict[str, Any]] = {}
    for r in repo.list_records("library", "library_snapshot", since):
        for x in r.payload.get("loans", []):
            loans[str(x["id"])] = x
    for loan_id, x in loans.items():
        raw = x.get("loan_date") or x.get("due")
        yield SearchDoc(
            ref=f"loan:{loan_id}",
            title=str(x.get("title") or ""),
            body=_short(x.get("author")),
            day=date.fromisoformat(str(raw)) if raw else None,
            url_hint="library",
        )
    latest = repo.latest_record("library", "library_snapshot")
    for x in latest.payload.get("reservations", []) if latest is not None else []:
        raw = x.get("reserved_on")
        yield SearchDoc(
            ref=f"reservation:{x['id']}",
            title=str(x.get("title") or ""),
            body=_short(f"reserved {x.get('state') or ''}"),
            day=date.fromisoformat(str(raw)) if raw else None,
            url_hint="library",
        )


def letterboxd_projection(repo: Repository, tz: ZoneInfo) -> Iterable[SearchDoc]:
    """Watched films (with the review text when there is one), by watch day."""
    for r in repo.list_records("letterboxd", "film_watch"):
        p = r.payload
        year = f" ({p['year']})" if p.get("year") else ""
        rating = f"{p['rating']} stars " if p.get("rating") else ""
        yield SearchDoc(
            ref=r.external_id,
            title=f"{p.get('title') or ''}{year}",
            body=_short(f"{rating}{p.get('review_text') or ''}".strip(), 400),
            day=_local_day(r.observed_at, tz),
            url_hint="letterboxd",
        )


def storygraph_projection(repo: Repository, tz: ZoneInfo) -> Iterable[SearchDoc]:
    """Books with author and read status, dated by the last read day."""
    for r in repo.list_records("storygraph", "book"):
        p = r.payload
        last = p.get("last_date_read")
        authors = ", ".join(str(a) for a in p.get("authors") or [])
        yield SearchDoc(
            ref=r.external_id,
            title=str(p.get("title") or ""),
            body=_short(f"{authors} {p.get('read_status') or ''}".strip()),
            day=date.fromisoformat(str(last)[:10]) if last else None,
            url_hint="storygraph",
        )


def instapaper_projection(repo: Repository, tz: ZoneInfo) -> Iterable[SearchDoc]:
    """Saved articles that still exist, title only, by the day they were saved."""
    for r in repo.list_records("instapaper", "bookmark"):
        p = r.payload
        if p.get("gone") or not p.get("title"):
            continue
        saved = p.get("saved_at")
        yield SearchDoc(
            ref=r.external_id,
            title=str(p["title"]),
            day=_local_day(datetime.fromisoformat(str(saved)), tz) if saved else None,
            url_hint="instapaper",
        )


def whats_on_projection(repo: Repository, tz: ZoneInfo) -> Iterable[SearchDoc]:
    """Events by their start day, with venue and kind as body."""
    for r in repo.list_records("whats_on", "event"):
        p = r.payload
        start = datetime.fromisoformat(str(p["start"]))
        if start.tzinfo is None:
            start = start.replace(tzinfo=tz)
        yield SearchDoc(
            ref=r.external_id,
            title=str(p.get("title") or ""),
            body=_short(f"{p.get('kind') or ''} {p.get('venue') or ''}".strip()),
            day=_local_day(start, tz),
            url_hint="whats_on",
        )


def github_projection(repo: Repository, tz: ZoneInfo) -> Iterable[SearchDoc]:
    """One row per local day with merged PRs (the day's last fetch of the 24h count)."""
    per_day: dict[date, int] = {}
    for r in repo.list_records("github", "dev_activity"):
        per_day[_local_day(r.observed_at, tz)] = int(r.payload.get("merged_24h") or 0)
    for day, n in sorted(per_day.items()):
        if n > 0:
            yield SearchDoc(
                ref=f"merged:{day.isoformat()}",
                title=f"{n} PR{'s' if n != 1 else ''} merged",
                body="github pull requests merged",
                day=day,
                url_hint="github",
            )


def birthdays_projection(repo: Repository, tz: ZoneInfo) -> Iterable[SearchDoc]:
    """People (name and birthday) and their open gift ideas; notes stay out of the index."""
    for p in repo.list_people():
        yield SearchDoc(
            ref=f"person:{p.id}",
            title=p.name,
            body=f"birthday {p.birth_day}/{p.birth_month}",
            url_hint="birthdays",
        )
        for g in repo.list_gift_ideas(p.id):
            if not g.done:
                yield SearchDoc(
                    ref=f"gift:{g.id}",
                    title=_short(g.text),
                    body=f"gift idea for {p.name}",
                    url_hint="birthdays",
                )


def capture_projection(repo: Repository, tz: ZoneInfo) -> Iterable[SearchDoc]:
    """Things shared to the hub: the note or the link, labelled with the source app and time."""
    for c in repo.list_captures(status=None, limit=100_000):
        local = c.created_at.astimezone(tz)
        title = _short(c.text or c.url, 120)
        label = f"shared{f' from {c.app}' if c.app else ''} {local:%Y-%m-%d %H:%M}"
        yield SearchDoc(
            ref=f"capture:{c.id}",
            title=title,
            body=_short(" ".join(x for x in (label, c.text if c.url else None, c.url) if x), 400),
            day=local.date(),
        )


NOTES_SOURCE = "notes"
MAX_NOTE_BODY = 200_000  # characters per note; tsvector rows stay far below the 1 MB limit


@dataclass(frozen=True)
class NoteSyncCounts:
    added: int
    changed: int
    removed: int
    unchanged: int


def note_doc(note: Note, tz: ZoneInfo) -> SearchDoc:
    """The index row of one note: ref = vault path, title and text searchable."""
    return SearchDoc(
        ref=note.path,
        title=note.title,
        body=note.text[:MAX_NOTE_BODY],
        day=_local_day(note.mtime, tz),
        url_hint="notes",
    )


def sync_notes(repo: Repository, notes: list[Note], now: datetime, tz: ZoneInfo) -> NoteSyncCounts:
    """Make the `note` table and the `notes` index rows match `notes` (the scanner's result,
    private notes already removed). Only new, changed and vanished notes are written."""
    stored = repo.note_shas()
    present = {n.path for n in notes}
    fresh = [n for n in notes if n.path not in stored]
    changed = [n for n in notes if n.path in stored and stored[n.path] != n.sha]
    gone = sorted(set(stored) - present)
    todo = fresh + changed
    repo.upsert_notes(
        [
            {
                "path": n.path,
                "title": n.title,
                "tags": list(n.tags),
                "links": list(n.links),
                "mtime": n.mtime,
                "sha": n.sha,
                "indexed_at": now,
            }
            for n in todo
        ]
    )
    if todo:
        repo.upsert_search_docs(NOTES_SOURCE, [note_doc(n, tz) for n in todo])
    repo.delete_notes(gone)
    # Also drop index rows of notes that left the vault or turned private, even if the note
    # table lost them earlier (the index must never keep a note the scanner no longer returns).
    repo.delete_search_docs(NOTES_SOURCE, gone)
    return NoteSyncCounts(len(fresh), len(changed), len(gone), len(notes) - len(todo))


PROJECTIONS: dict[str, Projection] = {
    "todoist": todoist_projection,
    "calendar": calendar_projection,
    "library": library_projection,
    "letterboxd": letterboxd_projection,
    "storygraph": storygraph_projection,
    "instapaper": instapaper_projection,
    "whats_on": whats_on_projection,
    "github": github_projection,
    "birthdays": birthdays_projection,
    "capture": capture_projection,
}

# Source (record source name) -> projection name, where they differ.
SOURCE_PROJECTION = {"gcal": "calendar"}


def reindex(
    repo: Repository,
    sources: Iterable[str] | None = None,
    tz: ZoneInfo | None = None,
) -> dict[str, tuple[int, int]]:
    """Re-project the sources (all when None); returns {source: (upserted, deleted)}.

    A projection that fails is logged and left out of the result; the others still run.
    """
    zone = tz or ZoneInfo("UTC")
    wanted = list(PROJECTIONS) if sources is None else list(sources)
    unknown = [s for s in wanted if s not in PROJECTIONS]
    if unknown:
        raise ValueError(f"no search projection for: {', '.join(sorted(unknown))}")
    result: dict[str, tuple[int, int]] = {}
    for source in wanted:
        try:
            with repo.session.begin_nested():  # a failing projection leaves no half-written rows
                docs = list(PROJECTIONS[source](repo, zone))
                result[source] = repo.sync_search_source(source, docs)
        except Exception:
            logger.exception("search projection %s failed", source)
            continue
        logger.info("search index %s: %d upserted, %d deleted", source, *result[source])
    return result


def make_reindex_jobs(
    settings: Settings, open_repo: OpenRepo
) -> tuple[Callable[[], Awaitable[None]], Callable[[str], Awaitable[None]]]:
    """(nightly full reindex, reindex of one source by its record-source name)."""
    tz = ZoneInfo(settings.timezone)

    def run(sources: list[str] | None) -> None:
        with open_repo() as repo:
            reindex(repo, sources, tz)
            repo.session.commit()

    async def nightly() -> None:
        await asyncio.to_thread(run, None)

    async def after_source(source: str) -> None:
        name = SOURCE_PROJECTION.get(source, source)
        if name in PROJECTIONS:
            await asyncio.to_thread(run, [name])

    return nightly, after_source
