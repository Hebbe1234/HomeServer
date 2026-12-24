import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime

import httpx

# The Danish Parliament's open data (OData v3, no key). Terms outcome: docs/folketing.md.
BASE_URL = "https://oda.ft.dk/api"
SAG_URL = f"{BASE_URL}/Sag"
VOTE_URL = f"{BASE_URL}/Afstemning"
USER_AGENT = "HomeServer-personal-hub/1.0 (daily read, personal use)"
TIMEOUT_SECONDS = 30.0
PAGE_SIZE = 100
PAGE_PAUSE_SECONDS = 1.0
MAX_PAGES = 100  # safety stop
BILL_TYPE_ID = 3  # Sag.typeid 3 = Lovforslag

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

Sleep = Callable[[float], Awaitable[None]]


class FolketingFetchError(Exception):
    """oda.ft.dk could not be reached or returned an unusable response."""


@dataclass(frozen=True)
class Bill:
    id: int
    number: str
    title: str
    summary: str
    status_id: int
    status: str
    vote_conclusion: str
    next_vote: date | None
    updated: datetime


@dataclass(frozen=True)
class Vote:
    id: int
    conclusion: str
    passed: bool | None
    step_id: int | None
    updated: datetime


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )


def _odata_time(moment: datetime) -> str:
    return f"datetime'{moment.replace(microsecond=0).isoformat()}'"


async def fetch_bills(
    client: httpx.AsyncClient,
    since: datetime,
    today: date,
    page_size: int = PAGE_SIZE,
    sleep: Sleep = asyncio.sleep,
) -> list[Bill]:
    """Bills (lovforslag) updated after `since`, all pages. `today` decides which stage
    dates still lie ahead."""
    params = {
        "$filter": f"typeid eq {BILL_TYPE_ID} and opdateringsdato gt {_odata_time(since)}",
        "$expand": "Sagsstatus,Sagstrin",
        "$orderby": "id",
    }
    items = await _fetch_all(client, SAG_URL, params, page_size, sleep)
    bills = (_parse_bill(item, today) for item in items)
    return [bill for bill in bills if bill is not None]


async def fetch_votes(
    client: httpx.AsyncClient,
    since: datetime,
    page_size: int = PAGE_SIZE,
    sleep: Sleep = asyncio.sleep,
) -> list[Vote]:
    """Votes (afstemninger) updated after `since`, all pages."""
    params = {"$filter": f"opdateringsdato gt {_odata_time(since)}", "$orderby": "id"}
    items = await _fetch_all(client, VOTE_URL, params, page_size, sleep)
    votes = (_parse_vote(item) for item in items)
    return [vote for vote in votes if vote is not None]


async def _fetch_all(
    client: httpx.AsyncClient,
    url: str,
    params: dict[str, str],
    page_size: int,
    sleep: Sleep,
) -> list[object]:
    found: list[object] = []
    for index in range(MAX_PAGES):
        if index:
            await sleep(PAGE_PAUSE_SECONDS)
        body = await _get_page(
            client,
            url,
            {**params, "$format": "json", "$top": str(page_size), "$skip": str(index * page_size)},
        )
        value = body.get("value")
        if not isinstance(value, list):
            raise FolketingFetchError("oda.ft.dk response has no 'value' list")
        found.extend(value)
        if len(value) < page_size:
            break
    return found


async def _get_page(
    client: httpx.AsyncClient, url: str, params: dict[str, str]
) -> dict[str, object]:
    try:
        response = await client.get(url, params=params)
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPStatusError as exc:
        raise FolketingFetchError(
            f"oda.ft.dk request failed: HTTP {exc.response.status_code}"
        ) from None
    except httpx.HTTPError as exc:
        raise FolketingFetchError(f"oda.ft.dk request failed: {type(exc).__name__}") from None
    except ValueError as exc:
        raise FolketingFetchError("oda.ft.dk returned a non-JSON body") from exc
    if not isinstance(body, dict):
        raise FolketingFetchError("oda.ft.dk returned an unexpected body")
    return body


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _moment(value: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _parse_bill(item: object, today: date) -> Bill | None:
    """None for entries without an id, title, status id or update time."""
    if not isinstance(item, dict):
        return None
    bill_id, status_id = item.get("id"), item.get("statusid")
    updated = _moment(item.get("opdateringsdato"))
    if not isinstance(bill_id, int) or not isinstance(status_id, int) or updated is None:
        return None
    title = _text(item.get("titel"))
    if not title:
        return None
    status = item.get("Sagsstatus")
    return Bill(
        id=bill_id,
        number=_text(item.get("nummer")),
        title=title,
        summary=_text(item.get("resume")),
        status_id=status_id,
        status=_text(status.get("status")) if isinstance(status, dict) else "",
        vote_conclusion=_text(item.get("afstemningskonklusion")),
        next_vote=_next_vote(item.get("Sagstrin"), today),
        updated=updated,
    )


def _next_vote(steps: object, today: date) -> date | None:
    """Earliest stage dated today or later whose title is a reading ('behandling')."""
    if not isinstance(steps, list):
        return None
    days: list[date] = []
    for step in steps:
        if not isinstance(step, dict) or "behandling" not in _text(step.get("titel")).lower():
            continue
        moment = _moment(step.get("dato"))
        if moment is not None and moment.date() >= today:
            days.append(moment.date())
    return min(days) if days else None


def _parse_vote(item: object) -> Vote | None:
    if not isinstance(item, dict):
        return None
    vote_id, updated = item.get("id"), _moment(item.get("opdateringsdato"))
    if not isinstance(vote_id, int) or updated is None:
        return None
    passed, step_id = item.get("vedtaget"), item.get("sagstrinid")
    return Vote(
        id=vote_id,
        conclusion=_text(item.get("konklusion")),
        passed=passed if isinstance(passed, bool) else None,
        step_id=step_id if isinstance(step_id, int) else None,
        updated=updated,
    )
