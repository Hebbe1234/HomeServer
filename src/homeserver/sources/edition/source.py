import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx

from homeserver.sources.base import Record, error_text
from homeserver.sources.edition.client import TIMEOUT_SECONDS, FeedError, fetch_feed

logger = logging.getLogger(__name__)

# Never ask a feed again within this long, even after a restart of the scheduler job.
MIN_REFETCH = timedelta(hours=20)


class EditionSource:
    """Morning headlines for The Edition: title, link, outlet and time, never a body.

    One conditional request per outlet per day (the job runs daily and the source also refuses
    to ask the same feed twice within 20 hours). A failing outlet is reported through
    `partial_error` and does not block the others; only if every outlet fails does the run fail.
    """

    name = "edition"

    def __init__(
        self,
        feeds: dict[str, str],
        interval_minutes: int,
        max_age_minutes: int,
        clock: Callable[[], datetime] | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.feeds = feeds
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self.partial_error: str | None = None
        self._clock = clock or (lambda: datetime.now(UTC))
        self._client = client
        self._etags: dict[str, str] = {}
        self._last_request: dict[str, datetime] = {}

    async def fetch(self) -> list[Record]:
        now = self._clock()
        records: list[Record] = []
        errors: list[str] = []
        attempted = 0
        client = self._client or httpx.AsyncClient(timeout=TIMEOUT_SECONDS)
        try:
            for outlet, url in self.feeds.items():
                last = self._last_request.get(outlet)
                if last is not None and now - last < MIN_REFETCH:
                    continue
                attempted += 1
                self._last_request[outlet] = now
                try:
                    result = await fetch_feed(client, outlet, url, self._etags.get(outlet))
                except FeedError as exc:
                    errors.append(error_text(exc))
                    logger.warning("edition feed %s failed: %s", outlet, exc)
                    continue
                if result.etag:
                    self._etags[outlet] = result.etag
                for item in result.items or []:
                    records.append(
                        Record(
                            source=self.name,
                            kind="headline",
                            external_id=f"{outlet}:{item.guid}",
                            payload={
                                "outlet": item.outlet,
                                "title": item.title,
                                "link": item.link,
                                "published": item.published.isoformat() if item.published else None,
                            },
                            observed_at=item.published or now,
                        )
                    )
        finally:
            if self._client is None:
                await client.aclose()
        self.partial_error = "; ".join(errors) if errors else None
        if attempted and len(errors) == attempted:
            self.partial_error = None
            raise FeedError("; ".join(errors))
        return records
