"""Pocket check: what to take along when leaving the house (pure rule, no DB).

`pocket_items` turns plain inputs into an ordered list of `PocketItem`s: books to return,
weather gear for the hour you are back, gifts for today's birthdays, errand tasks and the
always-carry list. The order is stable: return, weather, gift, errand, always.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

PocketKind = Literal["return", "weather", "gift", "errand", "always"]

RETURN_WITHIN_DAYS = 3  # books due within this many days (or overdue) are worth taking back
RAIN_PROB_THRESHOLD = 40.0  # percent
PRECIP_MM_THRESHOLD = 0.2  # mm in the hour
JACKET_BELOW_C = 12.0


@dataclass(frozen=True)
class PocketItem:
    kind: PocketKind
    text: str
    reason: str


@dataclass(frozen=True)
class BookDue:
    title: str
    due: date


@dataclass(frozen=True)
class ForecastHour:
    time: datetime  # start of the hour
    precip_prob: float | None  # percent
    precip_mm: float | None
    temp_c: float | None


@dataclass(frozen=True)
class BirthdayToday:
    name: str
    gift_idea: str | None


@dataclass(frozen=True)
class ErrandTask:
    title: str


def _hour_at(forecast: Sequence[ForecastHour], when: datetime) -> ForecastHour | None:
    """The forecast hour containing `when`."""
    for f in forecast:
        if (f.time.year, f.time.month, f.time.day, f.time.hour) == (
            when.year,
            when.month,
            when.day,
            when.hour,
        ):
            return f
    return None


def _return_items(now: datetime, books_due: Sequence[BookDue]) -> list[PocketItem]:
    items = []
    for b in sorted(books_due, key=lambda b: (b.due, b.title)):
        days = (b.due - now.date()).days
        if days > RETURN_WITHIN_DAYS:
            continue
        if days < 0:
            when = f"overdue by {-days} day{'s' if days != -1 else ''}"
        elif days == 0:
            when = "due today"
        else:
            when = f"due in {days} day{'s' if days != 1 else ''}"
        items.append(PocketItem("return", f"Return {b.title}", when))
    return items


def _weather_items(
    return_time: datetime | None, forecast: Sequence[ForecastHour]
) -> list[PocketItem]:
    if return_time is None:
        return []
    hour = _hour_at(forecast, return_time)
    if hour is None:
        return []
    at = f"{return_time:%H}:00"
    items = []
    if hour.precip_prob is not None and hour.precip_prob >= RAIN_PROB_THRESHOLD:
        items.append(
            PocketItem("weather", "Umbrella", f"{hour.precip_prob:.0f}% chance of rain at {at}")
        )
    elif hour.precip_mm is not None and hour.precip_mm >= PRECIP_MM_THRESHOLD:
        items.append(PocketItem("weather", "Umbrella", f"{hour.precip_mm:.1f} mm of rain at {at}"))
    if hour.temp_c is not None and hour.temp_c < JACKET_BELOW_C:
        items.append(PocketItem("weather", "Jacket", f"{hour.temp_c:.0f} C at {at}"))
    return items


def pocket_items(
    now: datetime,
    return_time: datetime | None,
    books_due: Sequence[BookDue],
    forecast: Sequence[ForecastHour],
    birthdays_today: Sequence[BirthdayToday],
    errand_tasks: Sequence[ErrandTask],
    always: Sequence[str],
) -> list[PocketItem]:
    items = _return_items(now, books_due)
    items += _weather_items(return_time, forecast)
    items += [
        PocketItem("gift", b.gift_idea, f"{b.name} has a birthday today")
        for b in birthdays_today
        if b.gift_idea
    ]
    items += [PocketItem("errand", t.title, "errand task") for t in errand_tasks]
    items += [PocketItem("always", a, "always carry") for a in always]
    return items
