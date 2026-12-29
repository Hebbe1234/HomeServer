"""17TRACK Tracking API v2.2 (see docs/parcels.md).

The key goes in a header; error messages carry only the status code or the API's error code,
never the key or a response body.
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx

BASE_URL = "https://api.17track.net/track/v2.2"
TIMEOUT_SECONDS = 30.0
ALREADY_REGISTERED = -18019901

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class ParcelsFetchError(Exception):
    """A 17TRACK call failed; the message never carries the key or a response body."""


@dataclass(frozen=True)
class TrackInfo:
    status: str  # 17TRACK's main status, see homeserver.parcels.parcel_status
    status_text: str | None
    eta: datetime | None
    last_event_at: datetime | None
    carrier: str | None


def _time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else None


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


class ParcelsClient:
    def __init__(self, api_key: str, http: httpx.AsyncClient) -> None:
        self._key = api_key
        self._http = http

    async def _post(self, what: str, path: str, item: dict[str, Any]) -> dict[str, Any]:
        try:
            response = await self._http.post(
                BASE_URL + path,
                json=[item],
                headers={"17token": self._key, "Content-Type": "application/json"},
                timeout=TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as exc:
            raise ParcelsFetchError(
                f"17track {what} failed: HTTP {exc.response.status_code}"
            ) from None
        except (httpx.HTTPError, ValueError) as exc:
            raise ParcelsFetchError(f"17track {what} failed: {type(exc).__name__}") from None
        if not isinstance(body, dict) or body.get("code") != 0:
            code = body.get("code") if isinstance(body, dict) else None
            raise ParcelsFetchError(f"17track {what} failed: code {code}")
        data = body.get("data")
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _rejection(what: str, data: dict[str, Any]) -> int | None:
        rejected = data.get("rejected") or []
        if not rejected:
            return None
        error = rejected[0].get("error") or {}
        code = error.get("code")
        return code if isinstance(code, int) else 0

    async def register(self, number: str, carrier: str | None) -> str | None:
        """Ask 17TRACK to follow the number; the carrier it settled on (or the given one)."""
        item: dict[str, Any] = {"number": number}
        if carrier is not None and carrier.isdigit():
            item["carrier"] = int(carrier)
        data = await self._post("register", "/register", item)
        code = self._rejection("register", data)
        if code == ALREADY_REGISTERED:
            return carrier
        if code is not None:
            raise ParcelsFetchError(f"17track register rejected the number: code {code}")
        accepted = data.get("accepted") or []
        found = accepted[0].get("carrier") if accepted else None
        return str(found) if found else carrier

    async def track(self, number: str, carrier: str | None) -> TrackInfo:
        """The latest status of a registered number."""
        item: dict[str, Any] = {"number": number}
        if carrier is not None and carrier.isdigit():
            item["carrier"] = int(carrier)
        data = await self._post("gettrackinfo", "/gettrackinfo", item)
        code = self._rejection("gettrackinfo", data)
        if code is not None:
            raise ParcelsFetchError(f"17track gettrackinfo rejected the number: code {code}")
        accepted = data.get("accepted") or []
        if not accepted:
            raise ParcelsFetchError("17track gettrackinfo returned nothing for the number")
        entry = accepted[0]
        info = entry.get("track_info") or {}
        latest = info.get("latest_status") or {}
        event = info.get("latest_event") or {}
        estimate = (info.get("time_metrics") or {}).get("estimated_delivery_date") or {}
        found = entry.get("carrier")
        return TrackInfo(
            status=str(latest.get("status") or ""),
            status_text=_text(event.get("description")) or _text(latest.get("sub_status")),
            eta=_time(estimate.get("to")) or _time(estimate.get("from")),
            last_event_at=_time(event.get("time_iso")),
            carrier=str(found) if found else carrier,
        )
