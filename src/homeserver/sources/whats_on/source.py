import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx

from homeserver.sources.base import Record, error_text
from homeserver.sources.whats_on.event import Event, EventAdapter, dedupe, dedupe_key

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 20.0
USER_AGENT = "HomeServer-personal-hub"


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
    """

    name = "whats_on"

    def __init__(
        self,
        adapters: list[EventAdapter],
        interval_minutes: int,
        max_age_minutes: int,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._adapters = adapters
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._now = now
        self.partial_error: str | None = None

    async def fetch(self) -> list[Record]:
        observed_at = self._now()
        events: list[Event] = []
        errors: list[str] = []
        async with httpx.AsyncClient(
            timeout=TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT}
        ) as client:
            for adapter in self._adapters:
                try:
                    events.extend(await adapter.fetch(client))
                except Exception as exc:
                    logger.warning("whats_on adapter %s failed: %s", adapter.name, error_text(exc))
                    errors.append(f"{adapter.name}: {error_text(exc)}")
        if errors and len(errors) == len(self._adapters):
            self.partial_error = None
            raise RuntimeError("; ".join(errors))
        self.partial_error = "; ".join(errors) if errors else None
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
