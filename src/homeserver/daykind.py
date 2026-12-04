"""Day kind: is a date a public holiday, a bridge day (klemmedag), a workday or a weekend?

Danish public holidays come from Nager.Date (free, no key), one request per year, cached in
the `holiday_year` table. When the API is down the same dates are computed from the Easter
rules, so the service never has to say "unknown".
"""

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum

import httpx
from sqlalchemy.orm import Session

from homeserver.store.models import HolidayYearRow

COUNTRY = "DK"
NAGER_URL = "https://date.nager.at/api/v3/PublicHolidays/{year}/{country}"
TIMEOUT_SECONDS = 15.0

logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

Holidays = Mapping[date, str]


class DayKind(StrEnum):
    WORKDAY = "workday"
    WEEKEND = "weekend"
    HOLIDAY = "holiday"
    BRIDGE = "bridge"


class HolidayFetchError(Exception):
    """Nager.Date could not be reached or returned an unusable response."""


def easter_sunday(year: int) -> date:
    """Gregorian Easter Sunday (anonymous / Meeus algorithm)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ell) // 451
    month, day = divmod(h + ell - 7 * m + 114, 31)
    return date(year, month, day + 1)


def fallback_holidays(year: int) -> dict[date, str]:
    """Danish public holidays from the Easter rules (Store Bededag was abolished in 2024)."""
    easter = easter_sunday(year)
    rules: list[tuple[date, str]] = [
        (date(year, 1, 1), "Nytårsdag"),
        (easter - timedelta(days=3), "Skærtorsdag"),
        (easter - timedelta(days=2), "Langfredag"),
        (easter, "Påskedag"),
        (easter + timedelta(days=1), "2. Påskedag"),
        (easter + timedelta(days=39), "Kristi Himmelfartsdag"),
        (easter + timedelta(days=49), "Pinsedag"),
        (easter + timedelta(days=50), "2. Pinsedag"),
        (date(year, 12, 25), "Juledag / 1. juledag"),
        (date(year, 12, 26), "2. juledag"),
    ]
    return dict(rules)


def parse_nager(body: object) -> dict[date, str]:
    """Public holidays (not the optional bank/school days) with their local names."""
    if not isinstance(body, list):
        raise HolidayFetchError("holiday feed is not a list")
    holidays: dict[date, str] = {}
    for item in body:
        if not isinstance(item, dict):
            continue
        types = item.get("types")
        if not isinstance(types, list) or "Public" not in types:
            continue
        try:
            day = date.fromisoformat(str(item["date"]))
        except (KeyError, ValueError):
            continue
        name = item.get("localName") or item.get("name")
        if isinstance(name, str) and name:
            holidays[day] = name
    if not holidays:
        raise HolidayFetchError("holiday feed has no public holidays")
    return holidays


async def fetch_holidays(
    client: httpx.AsyncClient, year: int, country: str = COUNTRY
) -> dict[date, str]:
    """One year of public holidays from Nager.Date."""
    try:
        response = await client.get(
            NAGER_URL.format(year=year, country=country), timeout=TIMEOUT_SECONDS
        )
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPStatusError as exc:
        raise HolidayFetchError(
            f"holiday request failed: HTTP {exc.response.status_code}"
        ) from None
    except httpx.HTTPError as exc:
        raise HolidayFetchError(f"holiday request failed: {type(exc).__name__}") from None
    except ValueError as exc:
        raise HolidayFetchError("holiday feed returned a non-JSON body") from exc
    return parse_nager(body)


async def holidays_for_years(
    session: Session, client: httpx.AsyncClient, years: Sequence[int], now: datetime
) -> dict[date, str]:
    """Holidays for the given years: cached rows first, then Nager.Date, then the Easter rules.

    Only fetched years are cached; a fallback year is retried on the next call.
    """
    result: dict[date, str] = {}
    for year in sorted(set(years)):
        row = session.get(HolidayYearRow, (COUNTRY, year))
        if row is not None:
            result.update({date.fromisoformat(k): v for k, v in row.holidays.items()})
            continue
        try:
            fetched = await fetch_holidays(client, year)
        except HolidayFetchError as exc:
            logger.warning("holidays %s: %s; using Easter rules", year, exc)
            result.update(fallback_holidays(year))
            continue
        session.add(
            HolidayYearRow(
                country=COUNTRY,
                year=year,
                holidays={d.isoformat(): n for d, n in fetched.items()},
                source="nager",
                fetched_at=now,
            )
        )
        session.flush()
        result.update(fetched)
    return result


def _off(d: date, holidays: Holidays) -> bool:
    return d.weekday() >= 5 or d in holidays


def day_kind(d: date, holidays: Holidays) -> DayKind:
    """Holiday, weekend, bridge (a workday squeezed between two days off, one a holiday) or workday.

    `holidays` must cover the day before and after `d` (pass neighbouring years at year ends).
    """
    if d in holidays:
        return DayKind.HOLIDAY
    if d.weekday() >= 5:
        return DayKind.WEEKEND
    before, after = d - timedelta(days=1), d + timedelta(days=1)
    if (
        _off(before, holidays)
        and _off(after, holidays)
        and (before in holidays or after in holidays)
    ):
        return DayKind.BRIDGE
    return DayKind.WORKDAY


def _years_around(start: date, end: date) -> list[int]:
    """Years needed to classify start..end (the neighbours of each end decide bridge days)."""
    return list(range((start - timedelta(days=1)).year, (end + timedelta(days=1)).year + 1))


def known_holidays(session: Session, start: date, end: date) -> dict[date, str]:
    """Holidays around start..end from the cache, else the Easter rules; no network."""
    result: dict[date, str] = {}
    for year in _years_around(start, end):
        row = session.get(HolidayYearRow, (COUNTRY, year))
        if row is not None:
            result.update({date.fromisoformat(k): v for k, v in row.holidays.items()})
        else:
            result.update(fallback_holidays(year))
    return result


def holiday_days(session: Session, start: date, end: date) -> set[date]:
    """Public holidays within start..end (cache or Easter rules)."""
    return {d for d in known_holidays(session, start, end) if start <= d <= end}


@dataclass(frozen=True)
class DayKindEntry:
    day: date
    kind: DayKind
    name: str | None  # local holiday name, only for holidays


def kinds_between(start: date, end: date, holidays: Holidays) -> list[DayKindEntry]:
    """The kind of every day from start to end inclusive."""
    entries = []
    for offset in range((end - start).days + 1):
        d = start + timedelta(days=offset)
        entries.append(DayKindEntry(d, day_kind(d, holidays), holidays.get(d)))
    return entries


async def day_kinds(
    session: Session, client: httpx.AsyncClient, start: date, end: date, now: datetime
) -> list[DayKindEntry]:
    """Day kinds for start..end, fetching and caching missing holiday years."""
    holidays = await holidays_for_years(session, client, _years_around(start, end), now)
    return kinds_between(start, end, holidays)
