import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import httpx

from homeserver.sources.base import Record, error_text
from homeserver.sources.whats_on.drift import RunStats, detect_drift, run_stats
from homeserver.sources.whats_on.event import Event, EventAdapter, dedupe, dedupe_key

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 20.0
USER_AGENT = "HomeServer-personal-hub"
DEFAULT_MIN_INTERVAL_MINUTES = 1440  # scrapers: at most once a day
RETRY_MIN_MINUTES = 60  # a failing adapter is retried at most hourly


class RunStatsStore(Protocol):
    """Per-adapter run stats for the drift sentinel (newest history first)."""

    def history(self, adapter: str) -> list[RunStats]: ...

    def add(self, adapter: str, at: datetime, stats: RunStats) -> None: ...


def event_payload(event: Event) -> dict[str, Any]:
    return {
        "kind": event.kind,
        "title": event.title,
        "venue": event.venue,
        "start": event.start.isoformat(),
        "end": event.end.isoformat() if event.end else None,
        "url": event.url,
        "provider": event.provider,
        "language": event.language,
        "three_d": event.three_d,
        "price": event.price,
        "extra": event.extra,
    }


class WhatsOnSource:
    """Events from all adapters as one `event` record each, keyed by the dedupe key.

    A failing adapter never stops the others: its error is reported through `partial_error`
    (shown in source status). Only when every adapter fails does the run fail.

    Each adapter has its own `min_interval_minutes` (default one day). An adapter that is not
    due is skipped: its stored events stay and it neither succeeds nor fails. The last run times
    start from `last_runs()` (the stored records' `observed_at` per provider) so a restart does
    not re-scrape everyone.
    """

    name = "whats_on"

    def __init__(
        self,
        adapters: list[EventAdapter],
        interval_minutes: int,
        max_age_minutes: int,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        last_runs: Callable[[], dict[str, datetime]] | None = None,
        stats_store: RunStatsStore | None = None,
    ) -> None:
        self._adapters = adapters
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._now = now
        self.partial_error: str | None = None
        self._last_runs = last_runs
        self._stats_store = stats_store
        self._drift: dict[str, str] = {}
        self._success: dict[str, datetime] = {}
        self._attempt: dict[str, datetime] = {}
        self._errors: dict[str, str] = {}
        self._loaded = False

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if self._last_runs is None:
            return
        try:
            stored = self._last_runs()
        except Exception as exc:
            logger.warning("whats_on could not load last runs: %s", error_text(exc))
            return
        for name, at in stored.items():
            self._success.setdefault(name, at)

    def _due(self, adapter: EventAdapter, now: datetime) -> bool:
        name = adapter.name
        if name in self._errors:  # failed last time: retry, but not more than hourly
            last = self._attempt.get(name)
            return last is None or now - last >= timedelta(minutes=RETRY_MIN_MINUTES)
        last = self._success.get(name)
        interval = getattr(adapter, "min_interval_minutes", DEFAULT_MIN_INTERVAL_MINUTES)
        return last is None or now - last >= timedelta(minutes=interval)

    def _check_drift(self, name: str, events: list[Event], at: datetime) -> None:
        """Compare this run with the adapter's own history, then store it. Never raises."""
        if self._stats_store is None:
            return
        stats = run_stats(events, at)
        try:
            message = detect_drift(name, stats, self._stats_store.history(name))
            self._stats_store.add(name, at, stats)
        except Exception as exc:
            logger.warning("whats_on drift check failed for %s: %s", name, error_text(exc))
            return
        if message:
            self._drift[name] = message
        else:
            self._drift.pop(name, None)

    async def fetch(self) -> list[Record]:
        self._load()
        observed_at = self._now()
        events: list[Event] = []
        attempted = 0
        due = [a for a in self._adapters if self._due(a, observed_at)]
        if due:
            async with httpx.AsyncClient(
                timeout=TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT}
            ) as client:
                for adapter in due:
                    attempted += 1
                    self._attempt[adapter.name] = observed_at
                    try:
                        fetched = await adapter.fetch(client)
                    except Exception as exc:
                        self._drift.pop(adapter.name, None)
                        logger.warning(
                            "whats_on adapter %s failed: %s", adapter.name, error_text(exc)
                        )
                        self._errors[adapter.name] = f"{adapter.name}: {error_text(exc)}"
                    else:
                        events.extend(fetched)
                        self._errors.pop(adapter.name, None)
                        self._success[adapter.name] = observed_at
                        self._check_drift(adapter.name, fetched, observed_at)
        if attempted and len(self._errors) == len(self._adapters):
            self.partial_error = None
            raise RuntimeError("; ".join(self._errors.values()))
        problems = [*self._errors.values(), *self._drift.values()]
        self.partial_error = "; ".join(problems) if problems else None
        return [
            Record(
                source=self.name,
                kind="event",
                external_id=dedupe_key(event),
                payload=event_payload(event),
                observed_at=observed_at,
            )
            for event in dedupe(events)
        ]
