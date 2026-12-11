from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx

TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 - public endpoint, not a secret
EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
TIMEOUT_SECONDS = 10.0
MAX_PAGES = 20  # safety net against a page token that never ends
BACKFILL_MAX_PAGES = 400  # about 100k events at 250 per page, for the one-off history backfill
NO_TITLE = "(no title)"


class GcalFetchError(Exception):
    """Google could not be reached or returned an unusable response."""


class GcalAuthError(GcalFetchError):
    """The refresh token or access token was rejected; the consent flow must be redone."""


@dataclass(frozen=True)
class GcalEvent:
    id: str
    summary: str
    start: str  # ISO datetime, or ISO date for all-day events
    end: str
    all_day: bool


@dataclass(frozen=True)
class GcalSeriesInstance:
    """One past instance of a recurring series, including cancelled and moved ones."""

    id: str  # the instance's own event id
    series_id: str  # recurringEventId
    original_start: str  # where the series scheduled it (ISO datetime or date)
    start: str | None  # where it actually is; None for a cancelled instance without a time
    status: str  # "cancelled", "moved" or "confirmed"
    summary: str | None = None  # the series title, when Google sends one


def _error_code(response: httpx.Response) -> str:
    """Google's short machine error code; never the free text, which may echo credentials."""
    try:
        body = response.json()
    except ValueError:
        return "error"
    error = body.get("error") if isinstance(body, dict) else None
    return error if isinstance(error, str) else "error"


async def refresh_access_token(
    client: httpx.AsyncClient, client_id: str, client_secret: str, refresh_token: str
) -> str:
    try:
        response = await client.post(
            TOKEN_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as exc:
        raise GcalFetchError(f"google token request failed: {type(exc).__name__}") from None
    if response.status_code in (400, 401):
        raise GcalAuthError(f"google refused the refresh token: {_error_code(response)}")
    if response.status_code != 200:
        raise GcalFetchError(f"google token request failed: HTTP {response.status_code}")
    try:
        token = response.json().get("access_token")
    except (ValueError, AttributeError):
        token = None
    if not isinstance(token, str) or not token:
        raise GcalFetchError("google token response has no access_token")
    return token


def _utc(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


async def fetch_events(
    client: httpx.AsyncClient,
    access_token: str,
    now: datetime,
    days: int,
    *,
    time_min: datetime | None = None,
    time_max: datetime | None = None,
    max_pages: int = MAX_PAGES,
) -> list[GcalEvent]:
    """Events from `now` for the next `days` days, recurring events expanded, ordered by start.

    `time_min`/`time_max` override that window (either one; the other keeps its default), and
    `max_pages` raises the paging limit for long windows such as the history backfill.
    """
    headers = {"Authorization": f"Bearer {access_token}"}
    params: dict[str, str] = {
        "singleEvents": "true",
        "orderBy": "startTime",
        "timeMin": _utc(time_min if time_min is not None else now),
        "timeMax": _utc(time_max if time_max is not None else now + timedelta(days=days)),
        "maxResults": "250",
    }
    events: list[GcalEvent] = []
    for _ in range(max_pages):
        try:
            response = await client.get(
                EVENTS_URL, headers=headers, params=params, timeout=TIMEOUT_SECONDS
            )
        except httpx.HTTPError as exc:
            raise GcalFetchError(f"google events request failed: {type(exc).__name__}") from None
        if response.status_code == 401:
            raise GcalAuthError("google rejected the access token")
        if response.status_code != 200:
            raise GcalFetchError(f"google events request failed: HTTP {response.status_code}")
        try:
            body = response.json()
        except ValueError:
            raise GcalFetchError("google returned a non-JSON body") from None
        items = body.get("items") if isinstance(body, dict) else None
        if not isinstance(items, list):
            raise GcalFetchError("google events response has no item list")
        events.extend(_parse_event(item) for item in items)
        token = body.get("nextPageToken")
        if not isinstance(token, str) or not token:
            return events
        params["pageToken"] = token
    raise GcalFetchError("google pagination did not terminate")


def _when(value: object) -> tuple[str, bool] | None:
    if not isinstance(value, dict):
        return None
    if isinstance(value.get("dateTime"), str):
        return value["dateTime"], False
    if isinstance(value.get("date"), str):
        return value["date"], True
    return None


def _parse_event(item: object) -> GcalEvent:
    if not isinstance(item, dict) or not item.get("id"):
        raise GcalFetchError("google event has no id")
    start = _when(item.get("start"))
    end = _when(item.get("end"))
    if start is None or end is None:
        raise GcalFetchError("google event has no start or end time")
    summary = item.get("summary")
    return GcalEvent(
        id=str(item["id"]),
        summary=summary if isinstance(summary, str) and summary else NO_TITLE,
        start=start[0],
        end=end[0],
        all_day=start[1],
    )


async def fetch_series_instances(
    client: httpx.AsyncClient,
    access_token: str,
    now: datetime,
    window_days: int,
    *,
    max_pages: int = MAX_PAGES,
) -> list[GcalSeriesInstance]:
    """Instances of recurring series from the last `window_days` days, cancelled ones included.

    Uses `singleEvents` with `showDeleted` so cancelled instances come back with their
    `originalStartTime`; events that do not belong to a series are skipped.
    """
    headers = {"Authorization": f"Bearer {access_token}"}
    params: dict[str, str] = {
        "singleEvents": "true",
        "showDeleted": "true",
        "timeMin": _utc(now - timedelta(days=window_days)),
        "timeMax": _utc(now),
        "maxResults": "250",
    }
    instances: list[GcalSeriesInstance] = []
    for _ in range(max_pages):
        try:
            response = await client.get(
                EVENTS_URL, headers=headers, params=params, timeout=TIMEOUT_SECONDS
            )
        except httpx.HTTPError as exc:
            raise GcalFetchError(f"google events request failed: {type(exc).__name__}") from None
        if response.status_code == 401:
            raise GcalAuthError("google rejected the access token")
        if response.status_code != 200:
            raise GcalFetchError(f"google events request failed: HTTP {response.status_code}")
        try:
            body = response.json()
        except ValueError:
            raise GcalFetchError("google returned a non-JSON body") from None
        items = body.get("items") if isinstance(body, dict) else None
        if not isinstance(items, list):
            raise GcalFetchError("google events response has no item list")
        for item in items:
            instance = _parse_series_instance(item)
            if instance is not None:
                instances.append(instance)
        token = body.get("nextPageToken")
        if not isinstance(token, str) or not token:
            return instances
        params["pageToken"] = token
    raise GcalFetchError("google pagination did not terminate")


def _parse_series_instance(item: object) -> GcalSeriesInstance | None:
    if not isinstance(item, dict):
        return None
    series_id = item.get("recurringEventId")
    original = _when(item.get("originalStartTime"))
    if not isinstance(series_id, str) or not series_id or not item.get("id") or original is None:
        return None
    start = _when(item.get("start"))
    start_value = start[0] if start is not None else None
    summary = item.get("summary")
    if item.get("status") == "cancelled":
        status = "cancelled"
    elif start_value is not None and start_value != original[0]:
        status = "moved"
    else:
        status = "confirmed"
    return GcalSeriesInstance(
        id=str(item["id"]),
        series_id=series_id,
        original_start=original[0],
        start=start_value,
        status=status,
        summary=summary if isinstance(summary, str) and summary else None,
    )
