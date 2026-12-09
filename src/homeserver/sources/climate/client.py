import logging
import re
from dataclasses import dataclass
from datetime import date

import httpx

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
TIMEOUT_SECONDS = 60.0  # 30 years of daily values take a few seconds to compute
FIRST_YEAR = 1940  # the archive's reanalysis starts here

# httpx logs every request URL at INFO, and ours carries the home coordinates.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class ClimateFetchError(Exception):
    """The Open-Meteo archive could not be reached or returned an unusable response."""


@dataclass(frozen=True)
class ClimateDay:
    day: date
    temp_mean: float | None
    precip_sum: float | None


def parse_base_years(value: str) -> tuple[int, int]:
    """'1991-2020' -> (1991, 2020); raises ValueError on anything else."""
    match = re.fullmatch(r"\s*(\d{4})\s*-\s*(\d{4})\s*", value)
    if match is None:
        raise ValueError(f"base years must look like 1991-2020, got {value!r}")
    start, end = int(match[1]), int(match[2])
    if start < FIRST_YEAR:
        raise ValueError(f"base years cannot start before {FIRST_YEAR}")
    if start > end:
        raise ValueError("base years must not end before they start")
    if end >= date.today().year:
        raise ValueError("base years must end before the current year")
    return start, end


async def fetch_daily(
    client: httpx.AsyncClient,
    lat: float,
    lon: float,
    timezone: str,
    start_year: int,
    end_year: int,
) -> list[ClimateDay]:
    """Daily mean temperature and precipitation for whole years, in one request."""
    params: dict[str, str | float | int] = {
        "latitude": lat,
        "longitude": lon,
        "start_date": f"{start_year}-01-01",
        "end_date": f"{end_year}-12-31",
        "daily": "temperature_2m_mean,precipitation_sum",
        "timezone": timezone,
    }
    try:
        response = await client.get(ARCHIVE_URL, params=params)
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPError as exc:
        raise ClimateFetchError(_describe(exc, lat, lon)) from None  # chained text has the URL
    except ValueError as exc:
        raise ClimateFetchError("open-meteo archive returned a non-JSON body") from exc
    return _parse(body)


def _describe(exc: httpx.HTTPError, lat: float, lon: float) -> str:
    """Error text for status/logs; must not contain the home coordinates (or request URL)."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"open-meteo archive request failed: HTTP {exc.response.status_code}"
    detail = str(exc)
    for secret in (str(lat), str(lon)):
        detail = detail.replace(secret, "<redacted>")
    return f"open-meteo archive request failed: {type(exc).__name__}: {detail}"


def _parse(body: object) -> list[ClimateDay]:
    daily = body.get("daily") if isinstance(body, dict) else None
    if not isinstance(daily, dict):
        raise ClimateFetchError("open-meteo archive response has no 'daily' object")
    times = daily.get("time")
    temps = daily.get("temperature_2m_mean")
    precs = daily.get("precipitation_sum")
    if not (isinstance(times, list) and isinstance(temps, list) and isinstance(precs, list)):
        raise ClimateFetchError("open-meteo archive response is missing daily series")
    rows: list[ClimateDay] = []
    try:
        for t, temp, prec in zip(times, temps, precs, strict=False):
            if temp is None and prec is None:
                continue
            rows.append(
                ClimateDay(
                    day=date.fromisoformat(str(t)),
                    temp_mean=None if temp is None else float(temp),
                    precip_sum=None if prec is None else float(prec),
                )
            )
    except (TypeError, ValueError) as exc:
        raise ClimateFetchError(f"open-meteo archive response has malformed fields: {exc}") from exc
    if not rows:
        raise ClimateFetchError("open-meteo archive response has no days")
    return rows
