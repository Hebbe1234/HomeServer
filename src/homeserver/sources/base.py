import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:  # avoid a runtime import cycle: the repository imports Record from here
    from homeserver.core.clock import Clock
    from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

MAX_ERROR_LENGTH = 300


def error_text(exc: BaseException) -> str:
    """The message stored as a source's last_error: never empty, capped in length."""
    text = str(exc) or type(exc).__name__
    if len(text) > MAX_ERROR_LENGTH:
        return text[: MAX_ERROR_LENGTH - 1] + "…"
    return text


@dataclass(frozen=True)
class Record:
    """One observation from a source. `observed_at` is timezone-aware UTC."""

    source: str
    kind: str
    external_id: str
    payload: dict[str, Any]
    observed_at: datetime

    def __post_init__(self) -> None:
        if self.observed_at.tzinfo is None or self.observed_at.utcoffset() is None:
            raise ValueError("Record.observed_at must be timezone-aware")
        object.__setattr__(self, "observed_at", self.observed_at.astimezone(UTC))


@dataclass(frozen=True)
class SourceStatus:
    """Health of a source's fetches. Datetimes are timezone-aware UTC."""

    source: str
    last_success: datetime | None
    last_error: str | None
    last_attempt: datetime | None


class Source(Protocol):
    name: str
    interval_minutes: int
    max_age_minutes: int  # data older than this counts as stale

    async def fetch(self) -> list[Record]: ...


# Sources whose past cannot be fetched again, with the reason (a missed run is a permanent gap).
NON_REPLAYABLE_REASONS = {
    "weather": "observes only the current conditions",
    "fuel": "the price feed has no history",
    "network": "observes only the current state of the network",
    "line": "measures only the line as it is right now",
    "server": "observes only the current health of the server",
    "squeeze": "observes only the current pressure on the server",
    "commute": "observes only the current travel time",
    "space_weather": "observes only the current conditions",
    "todoist": "the task list is a live snapshot; history cannot be asked for",
    "checkin": "answers are given by the owner at the time and cannot be re-asked",
}
NON_REPLAYABLE = frozenset(NON_REPLAYABLE_REASONS)


def is_replayable(source: object) -> bool:
    """Whether a missed run can be made up later. A source may set `replayable` itself
    (the non_replayable marker); otherwise the known observe-only sources are non-replayable."""
    name = getattr(source, "name", "")
    return bool(getattr(source, "replayable", name not in NON_REPLAYABLE))


class Backfillable(Protocol):
    """Optional: a source whose history can be fetched again, detected like partial_error."""

    async def backfill(self, start: datetime, end: datetime) -> list["Record"]: ...


class SourceRegistry:
    def __init__(self) -> None:
        self._sources: list[Source] = []

    def register(self, source: Source) -> None:
        if any(s.name == source.name for s in self._sources):
            raise ValueError(f"source already registered: {source.name}")
        self._sources.append(source)

    def all(self) -> list[Source]:
        return list(self._sources)


async def run_source(source: Source, repo: "Repository", clock: "Clock") -> bool:
    """Fetch once and store the result atomically; never raises. Returns whether it succeeded.

    All upserts and the success mark share one transaction. On any failure that work is
    rolled back (previously stored data is untouched) and the error is recorded separately.
    """
    session = repo.session
    started_at = clock.now()

    def store(records: list[Record]) -> None:
        for record in records:
            repo.upsert_record(record)
        # A source whose records are a whole list may drop what left it, in the same transaction.
        prune = getattr(source, "prune", None)
        if prune is not None:
            prune(repo, records)
        repo.mark_success(source.name, clock.now())
        # A source that served part of its data may report what failed; it shows as last_error
        # while last_success stays current.
        partial = getattr(source, "partial_error", None)
        if isinstance(partial, str) and partial:
            repo.mark_error(source.name, clock.now(), error_text(RuntimeError(partial)))
        # Run log (a failed insert is swallowed by add_run, it never breaks the run).
        repo.add_run(source.name, started_at, True, len(records), None)
        session.commit()

    def store_error(exc: Exception) -> None:
        session.rollback()
        repo.mark_error(source.name, clock.now(), error_text(exc))
        repo.add_run(source.name, started_at, False, 0, error_text(exc))
        session.commit()

    # The repository is synchronous: run its calls in a worker thread so they never block the
    # event loop (the session is only used by one thread at a time).
    try:
        records = await source.fetch()
        await asyncio.to_thread(store, records)
        logger.info("source %s fetched %d records", source.name, len(records))
        return True
    except Exception as exc:
        logger.exception("source %s failed", source.name)
        try:
            await asyncio.to_thread(store_error, exc)
        except Exception:
            logger.exception("could not record error for source %s", source.name)
            await asyncio.to_thread(session.rollback)
    return False
