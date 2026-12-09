import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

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


@dataclass(frozen=True)
class ShippedPr:
    """A merged PR as kept for the shipped log. The PR body is never read into this."""

    number: int
    title: str
    merged_at: datetime
    author: str
    labels: list[str]


MERGED_WINDOW_DAYS = 14
MERGED_MAX_PAGES = 5


def _pr_from_item(item: Any) -> ShippedPr | None:
    if not isinstance(item, dict):
        return None
    merged_at = (item.get("pull_request") or {}).get("merged_at")
    number = item.get("number")
    if not merged_at or not isinstance(number, int) or isinstance(number, bool):
        return None
    try:
        when = datetime.fromisoformat(str(merged_at).replace("Z", "+00:00"))
    except ValueError:
        return None
    return ShippedPr(
        number=number,
        title=str(item.get("title") or ""),
        merged_at=when,
        author=str((item.get("user") or {}).get("login") or ""),
        labels=[
            str(x["name"]) for x in item.get("labels") or [] if isinstance(x, dict) and "name" in x
        ],
    )


async def fetch_merged_prs(client: httpx.AsyncClient, repo: str, now: datetime) -> list[ShippedPr]:
    """PRs merged in the last 14 days (number, title, merge time, author, labels; no body)."""
    since = (now - timedelta(days=MERGED_WINDOW_DAYS)).strftime("%Y-%m-%d")
    out: list[ShippedPr] = []
    for page in range(1, MERGED_MAX_PAGES + 1):
        try:
            response = await client.get(
                SEARCH_URL,
                params={
                    "q": f"repo:{repo} is:pr is:merged merged:>={since}",
                    "per_page": 100,
                    "page": page,
                },
            )
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as exc:
            raise GithubFetchError(
                f"github request failed: HTTP {exc.response.status_code}"
            ) from None
        except httpx.HTTPError as exc:
            raise GithubFetchError(f"github request failed: {type(exc).__name__}") from None
        except ValueError:
            raise GithubFetchError("github returned a non-JSON body") from None
        items = body.get("items") if isinstance(body, dict) else None
        if not isinstance(items, list):
            raise GithubFetchError("github response has no items")
        out.extend(pr for pr in map(_pr_from_item, items) if pr is not None)
        if len(items) < 100:
            break
    return out


async def fetch_counts(client: httpx.AsyncClient, repo: str, now: datetime) -> GithubCounts:
    """Read-only counts from the search API. The window is a rolling 24 h back from `now`."""
    since = (now - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    backlog = await _total(client, f"repo:{repo} is:issue is:open -label:idea")
    ideas = await _total(client, f"repo:{repo} is:issue is:open label:idea")
    merged = await _total(client, f"repo:{repo} is:pr is:merged merged:>={since}")
    merged_total = await _total(client, f"repo:{repo} is:pr is:merged")
    return GithubCounts(backlog=backlog, ideas=ideas, merged_24h=merged, merged_total=merged_total)
