import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx

from homeserver.sources.base import Record, error_text
from homeserver.sources.edition.client import TIMEOUT_SECONDS, FeedError
from homeserver.sources.news.client import NewsFeed, fetch_news_feed

logger = logging.getLogger(__name__)

# Only items published this recently count, so a first run or a long outage never replays old news.
MAX_ITEM_AGE = timedelta(hours=3)


class NewsSource:
    """Breaking headlines: one `breaking` record per flagged item, keyed by its link.

    Which items are breaking is decided only by each feed's configured marker (see
    docs/news-sources.md: the spike found no reliable marker, so nothing is configured by
    default). A failing feed is reported through `partial_error`; if every feed fails the run
    fails, so the source goes stale instead of old items looking fresh.
    """

    name = "news"

    def __init__(
        self,
        feeds: list[NewsFeed],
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
        self._modified: dict[str, str] = {}

    async def fetch(self) -> list[Record]:
        now = self._clock()
        records: list[Record] = []
        errors: list[str] = []
        client = self._client or httpx.AsyncClient(timeout=TIMEOUT_SECONDS)
        try:
            for feed in self.feeds:
                try:
                    result = await fetch_news_feed(
                        client, feed, self._etags.get(feed.name), self._modified.get(feed.name)
                    )
                except FeedError as exc:
                    errors.append(error_text(exc))
                    logger.warning("news feed %s failed: %s", feed.name, exc)
                    continue
                if result.etag:
                    self._etags[feed.name] = result.etag
                if result.last_modified:
                    self._modified[feed.name] = result.last_modified
                for item in result.items or []:
                    if now - item.published > MAX_ITEM_AGE:
                        continue
                    records.append(
                        Record(
                            source=self.name,
                            kind="breaking",
                            external_id=item.link,
                            payload={
                                "title": item.title,
                                "link": item.link,
                                "source": item.source,
                                "published": item.published.isoformat(),
                            },
                            observed_at=item.published,
                        )
                    )
        finally:
            if self._client is None:
                await client.aclose()
        self.partial_error = "; ".join(errors) if errors else None
        if self.feeds and len(errors) == len(self.feeds):
            self.partial_error = None
            raise FeedError("; ".join(errors))
        return records
