from collections.abc import Awaitable, Callable
from dataclasses import asdict
from datetime import UTC, datetime

import httpx

from homeserver.sources.base import Record
from homeserver.sources.github.client import TIMEOUT_SECONDS, GithubCounts, fetch_counts

CountsFetcher = Callable[[str, datetime], Awaitable[GithubCounts]]


class GithubSource:
    """One dev_activity record per run (keyed by run time), so the counts build up a history."""

    name = "github"

    def __init__(
        self,
        token: str,
        repo: str,
        interval_minutes: int,
        max_age_minutes: int,
        fetch_counts: CountsFetcher | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._token = token
        self._repo = repo
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._fetch_counts = fetch_counts or self._fetch_from_github
        self._now = now

    async def _fetch_from_github(self, repo: str, now: datetime) -> GithubCounts:
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, headers=headers) as client:
            return await fetch_counts(client, repo, now)

    async def fetch(self) -> list[Record]:
        observed_at = self._now()
        counts = await self._fetch_counts(self._repo, observed_at)
        return [
            Record(
                source=self.name,
                kind="dev_activity",
                external_id=observed_at.isoformat(),
                payload=asdict(counts),
                observed_at=observed_at,
            )
        ]
