"""Winter daylight helpers over the daily sun times the weather source stores."""

from datetime import date, time
from zoneinfo import ZoneInfo

from homeserver.sources.weather.client import DailyLight


def sunset_after_again(
    days: list[DailyLight], tz: ZoneInfo, today: date, after: time = time(16, 0)
) -> date | None:
    """First day on or after `today` whose local sunset is later than `after`.

    None when no stored day qualifies (e.g. mid-winter, beyond the forecast horizon).
    """
    for day in sorted(days, key=lambda d: d.day):
        if date.fromisoformat(day.day) < today:
            continue
        if day.sunset.astimezone(tz).time() > after:
            return date.fromisoformat(day.day)
    return None
