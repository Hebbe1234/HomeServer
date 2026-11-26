import html
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from homeserver.sources.whats_on.event import Event
from homeserver.sources.whats_on.skraaen import AdapterError

# The programme page (akkc.dk/det-sker/) fills itself from this public call; one request
# returns every upcoming show, one row per date.
AJAX_URL = "https://akkc.dk/wp-admin/admin-ajax.php"
VENUE = "Aalborg Kongres & Kultur Center"
TIMEOUT_SECONDS = 20.0
PER_PAGE = 300

_THEATRE = {"teater", "musical", "ballet", "comedy", "show", "familieforestilling"}
_CONCERT = {"koncert", "julekoncert"}


def _kind(genres: list[str]) -> str:
    folded = {g.casefold() for g in genres}
    if folded & _THEATRE:
        return "theatre"
    if folded & _CONCERT:
        return "concert"
    return "other"


def parse_events(body: Any, tz: ZoneInfo) -> list[Event]:
    """One event per row of the programme call. Any unreadable row fails the whole page."""
    try:
        if body["success"] is not True:
            raise AdapterError("akkc programme call reported failure")
        rows = body["data"]["events"]
        events: list[Event] = []
        for row in rows:
            hall = str(row.get("venue") or "").strip()
            price = float(row.get("price_min") or 0)
            events.append(
                Event(
                    kind=_kind([str(g) for g in row.get("genres") or []]),
                    title=html.unescape(str(row["title"])).strip(),
                    venue=f"{VENUE}: {hall}" if hall else VENUE,
                    start=datetime.fromtimestamp(int(row["next_ts"]), tz),
                    url=str(row["url"]),
                    provider="akkc",
                    price=price if price > 0 else None,
                )
            )
    except AdapterError:
        raise
    except (KeyError, TypeError, ValueError):
        raise AdapterError("akkc programme call has an unexpected shape (layout changed)") from None
    return events


class AkkcAdapter:
    name = "akkc"
    min_interval_minutes = 1440  # at most once a day

    def __init__(self, tz: ZoneInfo) -> None:
        self._tz = tz

    async def fetch(self, client: httpx.AsyncClient) -> list[Event]:
        params: dict[str, str | int] = {
            "action": "bbh_filter_events",
            "price_min": 0,
            "price_max": 99999,
            "per_page": PER_PAGE,
            "offset": 0,
        }
        try:
            response = await client.get(AJAX_URL, params=params, timeout=TIMEOUT_SECONDS)
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as exc:
            raise AdapterError(f"akkc request failed: HTTP {exc.response.status_code}") from None
        except httpx.HTTPError as exc:
            raise AdapterError(f"akkc request failed: {type(exc).__name__}") from None
        except ValueError:
            raise AdapterError("akkc response is not JSON (blocked or layout changed)") from None
        return parse_events(body, self._tz)
