import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

import httpx

SEARCH_URL = "https://api.github.com/search/issues"
TIMEOUT_SECONDS = 15.0

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class GithubFetchError(Exception):
    """GitHub could not be reached or returned an unusable response (never includes the token)."""


@dataclass(frozen=True)
class GithubCounts:
    backlog: int  # open issues, without PRs and without the `idea` label
    ideas: int  # open issues labelled `idea`
    merged_24h: int  # PRs merged in the 24 hours before `now`
    merged_total: int  # all PRs ever merged (running total)


async def _total(client: httpx.AsyncClient, query: str) -> int:
    # per_page=1: only total_count is needed, so each number costs one small call.
    try:
        response = await client.get(SEARCH_URL, params={"q": query, "per_page": 1})
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPStatusError as exc:
        raise GithubFetchError(f"github request failed: HTTP {exc.response.status_code}") from None
    except httpx.HTTPError as exc:
        raise GithubFetchError(f"github request failed: {type(exc).__name__}") from None
    except ValueError:
        raise GithubFetchError("github returned a non-JSON body") from None
    total = body.get("total_count") if isinstance(body, dict) else None
    if not isinstance(total, int) or isinstance(total, bool):
        raise GithubFetchError("github response has no total_count")
    return total


async def fetch_counts(client: httpx.AsyncClient, repo: str, now: datetime) -> GithubCounts:
    """Read-only counts from the search API. The window is a rolling 24 h back from `now`."""
    since = (now - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    backlog = await _total(client, f"repo:{repo} is:issue is:open -label:idea")
    ideas = await _total(client, f"repo:{repo} is:issue is:open label:idea")
    merged = await _total(client, f"repo:{repo} is:pr is:merged merged:>={since}")
    merged_total = await _total(client, f"repo:{repo} is:pr is:merged")
    return GithubCounts(
        backlog=backlog, ideas=ideas, merged_24h=merged, merged_total=merged_total
    )
