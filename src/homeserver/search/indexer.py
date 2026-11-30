"""Search indexer: one projection per source turns stored records into search documents.

`reindex` rebuilds the index rows of the chosen sources from the records, so it is idempotent and
drops rows whose record is gone. Modelled on the lifelog timeline adapters (timeline.py): only
titles and short text leave a projection, never raw payloads.
"""

import logging
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from homeserver.history import completions_from_snapshots
from homeserver.queries import DEDUP_WINDOW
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


PROJECTIONS: dict[str, Projection] = {
    "todoist": todoist_projection,
    "calendar": calendar_projection,
}


def reindex(
    repo: Repository,
    sources: Iterable[str] | None = None,
    tz: ZoneInfo | None = None,
) -> dict[str, tuple[int, int]]:
    """Re-project the sources (all when None); returns {source: (upserted, deleted)}."""
    zone = tz or ZoneInfo("UTC")
    wanted = list(PROJECTIONS) if sources is None else list(sources)
    unknown = [s for s in wanted if s not in PROJECTIONS]
    if unknown:
        raise ValueError(f"no search projection for: {', '.join(sorted(unknown))}")
    result: dict[str, tuple[int, int]] = {}
    for source in wanted:
        docs = list(PROJECTIONS[source](repo, zone))
        result[source] = repo.sync_search_source(source, docs)
        logger.info("search index %s: %d upserted, %d deleted", source, *result[source])
    return result
