import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx

# Eloverblik customer API (Energinet). The refresh token (valid a year, made on eloverblik.dk) is
# exchanged for a 24 h access token. Response shapes follow the community wrapper pyeloverblik;
# the parsers tolerate missing fields because the first real response may differ.
# Tokens are never logged and never put in error messages.
BASE_URL = "https://api.eloverblik.dk/CustomerApi"
TIMEOUT_SECONDS = 30.0
# The API refuses time series spans above 730 days.
MAX_SPAN_DAYS = 730
TOKEN_LIFETIME = timedelta(hours=24)
TOKEN_REFRESH_MARGIN = timedelta(minutes=60)
LOCAL_TZ = ZoneInfo("Europe/Copenhagen")

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class MeterFetchError(Exception):
    """Eloverblik could not be reached or returned an unusable response."""


class MeterAuthError(MeterFetchError):
    """The refresh token was rejected (expired or revoked), or the access token was refused."""


class MeterRateLimitError(MeterFetchError):
    """Eloverblik answered 429; try again later."""


class MeterPartialDayError(MeterFetchError):
    """A day arrived with fewer hourly values than the day has hours."""

    def __init__(self, day: date, got: int, expected: int) -> None:
        super().__init__(f"{day}: {got} of {expected} hourly values")
        self.day = day


@dataclass(frozen=True)
class MeterDay:
    day: date  # local (Copenhagen) calendar day
    kwh: list[float]  # one value per hour; 23 or 25 on DST days
    quality: list[str]  # Eloverblik quality code per hour ("A01" measured, "A02" estimated ...)


@dataclass(frozen=True)
class Tariff:
    name: str
    hourly: list[float]  # DKK per kWh, one value per hour of the day; a single value is flat


@dataclass(frozen=True)
class Fee:
    name: str
    dkk: float  # per kWh for fees, per period for subscriptions


@dataclass(frozen=True)
class Charges:
    tariffs: list[Tariff] = field(default_factory=list)
    subscriptions: list[Fee] = field(default_factory=list)
    fees: list[Fee] = field(default_factory=list)


def _num(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _hours_in_day(day: date) -> int:
    start = datetime.combine(day, time.min, LOCAL_TZ).astimezone(UTC)
    end = datetime.combine(day + timedelta(days=1), time.min, LOCAL_TZ).astimezone(UTC)
    return round((end - start).total_seconds() / 3600)


def parse_time_series(body: object) -> list[MeterDay]:
    """Hourly readings per local day, oldest first. A partial day raises MeterPartialDayError."""
    if not isinstance(body, dict):
        raise MeterFetchError("time series response is not an object")
    found: dict[date, tuple[list[float], list[str]]] = {}
    for result in _list(body.get("result")):
        doc = _dict(_dict(result).get("MyEnergyData_MarketDocument"))
        for series in _list(doc.get("TimeSeries")):
            for period in _list(_dict(series).get("Period")):
                _parse_period(_dict(period), found)
    days: list[MeterDay] = []
    for day in sorted(found):
        kwh, quality = found[day]
        expected = _hours_in_day(day)
        if len(kwh) != expected:
            raise MeterPartialDayError(day, len(kwh), expected)
        days.append(MeterDay(day, kwh, quality))
    return days


def _parse_period(
    period: dict[str, object], found: dict[date, tuple[list[float], list[str]]]
) -> None:
    start_raw = _dict(period.get("timeInterval")).get("start")
    try:
        start = datetime.fromisoformat(str(start_raw).replace("Z", "+00:00"))
    except ValueError:
        return
    if start.tzinfo is None:
        start = start.replace(tzinfo=UTC)
    day = start.astimezone(LOCAL_TZ).date()
    points: list[tuple[int, float, str]] = []
    for point in _list(period.get("Point")):
        p = _dict(point)
        position = _num(p.get("position"))
        value = _num(p.get("out_Quantity.quantity"))
        if position is None or value is None:
            continue
        points.append((int(position), value, str(p.get("out_Quantity.quality") or "")))
    if not points:
        return
    points.sort()
    # A repeated period for the same day replaces the earlier one.
    found[day] = ([v for _, v, _ in points], [q for _, _, q in points])


def parse_charges(body: object) -> Charges:
    if not isinstance(body, dict):
        raise MeterFetchError("charges response is not an object")
    tariffs: list[Tariff] = []
    subscriptions: list[Fee] = []
    fees: list[Fee] = []
    for result in _list(body.get("result")):
        inner = _dict(_dict(result).get("result"))
        for t in _list(inner.get("tariffs")):
            tariff = _parse_tariff(_dict(t))
            if tariff:
                tariffs.append(tariff)
        for key, out in (("subscriptions", subscriptions), ("fees", fees)):
            for f in _list(inner.get(key)):
                fee = _parse_fee(_dict(f))
                if fee:
                    out.append(fee)
    return Charges(tariffs, subscriptions, fees)


def _parse_tariff(item: dict[str, object]) -> Tariff | None:
    name = item.get("name")
    if not isinstance(name, str):
        return None
    hourly = [
        v for p in _list(item.get("prices")) if (v := _num(_dict(p).get("price"))) is not None
    ]
    if not hourly and (flat := _num(item.get("price"))) is not None:
        hourly = [flat]
    return Tariff(name, hourly) if hourly else None


def _parse_fee(item: dict[str, object]) -> Fee | None:
    name, price = item.get("name"), _num(item.get("price"))
    return Fee(name, price) if isinstance(name, str) and price is not None else None


class MeterClient:
    """Eloverblik access for one metering point; the access token is cached until near expiry."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        refresh_token: str,
        metering_point: str,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._http = http
        self._refresh_token = refresh_token
        self._metering_point = metering_point
        self._clock = clock
        self._access_token: str | None = None
        self._access_expires = datetime.min.replace(tzinfo=UTC)

    async def _access(self) -> str:
        if self._access_token and self._clock() < self._access_expires - TOKEN_REFRESH_MARGIN:
            return self._access_token
        body = await self._request(
            "GET", "/api/Token", {"Authorization": f"Bearer {self._refresh_token}"}
        )
        token = _dict(body).get("result")
        if not isinstance(token, str) or not token:
            raise MeterFetchError("token response has no access token")
        self._access_token = token
        self._access_expires = self._clock() + TOKEN_LIFETIME
        return token

    async def _post(self, path: str) -> object:
        token = await self._access()
        payload = {"meteringPoints": {"meteringPoint": [self._metering_point]}}
        try:
            return await self._request("POST", path, {"Authorization": f"Bearer {token}"}, payload)
        except MeterAuthError:
            self._access_token = None
            raise

    async def _request(
        self, method: str, path: str, headers: dict[str, str], payload: object = None
    ) -> object:
        try:
            response = await self._http.request(
                method, BASE_URL + path, headers=headers, json=payload, timeout=TIMEOUT_SECONDS
            )
        except httpx.HTTPError as exc:
            raise MeterFetchError(f"eloverblik request failed: {type(exc).__name__}") from None
        status = response.status_code
        if status in (401, 403):
            raise MeterAuthError(f"eloverblik rejected the token: HTTP {status}")
        if status == 429:
            raise MeterRateLimitError("eloverblik rate limit: HTTP 429")
        if status >= 400:
            raise MeterFetchError(f"eloverblik request failed: HTTP {status}")
        try:
            return response.json()
        except ValueError:
            raise MeterFetchError("eloverblik returned a non-JSON body") from None

    async def fetch_time_series(
        self, first: date, last: date, max_days: int = MAX_SPAN_DAYS
    ) -> list[MeterDay]:
        """Hourly readings for first..last inclusive, requested in spans of at most max_days."""
        merged: dict[date, MeterDay] = {}
        start = first
        while start <= last:
            end = min(start + timedelta(days=max_days), last + timedelta(days=1))
            path = f"/api/meterdata/gettimeseries/{start.isoformat()}/{end.isoformat()}/Hour"
            for day in parse_time_series(await self._post(path)):
                merged[day.day] = day
            start = end
        return [merged[d] for d in sorted(merged)]

    async def fetch_charges(self) -> Charges:
        return parse_charges(await self._post("/api/meteringpoints/meteringpoint/getcharges"))
