from collections.abc import Awaitable, Callable
from dataclasses import asdict
from datetime import UTC, datetime

import httpx

from homeserver.sources.base import Record
from homeserver.sources.github.client import (
    TIMEOUT_SECONDS,
    GithubCounts,
    ShippedPr,
    fetch_counts,
    fetch_merged_prs,
)

CountsFetcher = Callable[[str, datetime], Awaitable[GithubCounts]]
PrsFetcher = Callable[[str, datetime], Awaitable[list[ShippedPr]]]


class GithubSource:
    """One dev_activity record per run (keyed by run time), so the counts build up a history.

    Also one merged_pr record per PR merged in the last 14 days, keyed by PR number so a re-run
    updates in place (no duplicates). Only number, title, merge time, author and labels are kept.
    """

    name = "github"

    def __init__(
        self,
        token: str,
        repo: str,
        interval_minutes: int,
        max_age_minutes: int,
        fetch_counts: CountsFetcher | None = None,
        fetch_prs: PrsFetcher | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._token = token
        self._repo = repo
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._fetch_counts = fetch_counts or self._fetch_from_github
        self._fetch_prs = fetch_prs or self._fetch_prs_from_github
        self._now = now

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    async def _fetch_from_github(self, repo: str, now: datetime) -> GithubCounts:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, headers=self._headers()) as client:
            return await fetch_counts(client, repo, now)

    async def _fetch_prs_from_github(self, repo: str, now: datetime) -> list[ShippedPr]:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, headers=self._headers()) as client:
            return await fetch_merged_prs(client, repo, now)

    async def fetch(self) -> list[Record]:
        observed_at = self._now()
        counts = await self._fetch_counts(self._repo, observed_at)
        prs = await self._fetch_prs(self._repo, observed_at)
        records = [
            Record(
                source=self.name,
                kind="dev_activity",
                external_id=observed_at.isoformat(),
                payload=asdict(counts),
                observed_at=observed_at,
            )
        ]
        records.extend(
            Record(
                source=self.name,
                kind="merged_pr",
                external_id=str(pr.number),
                payload={
                    "number": pr.number,
                    "title": pr.title,
                    "merged_at": pr.merged_at.isoformat(),
                    "author": pr.author,
                    "labels": pr.labels,
                },
                observed_at=pr.merged_at,
            )
            for pr in prs
        )
        return records
