"""Plain-text rendering of the daily brief (deterministic, no LLM)."""

from homeserver.queries import BriefLoan, BriefResult

# WMO weather codes as sent by Open-Meteo (mirrors web/src/weather.ts, lower case).
CONDITIONS: dict[int, str] = {
    0: "clear sky",
    1: "mainly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "rime fog",
    51: "light drizzle",
    53: "drizzle",
    55: "heavy drizzle",
    56: "freezing drizzle",
    57: "heavy freezing drizzle",
    61: "light rain",
    63: "rain",
    65: "heavy rain",
    66: "freezing rain",
    67: "heavy freezing rain",
    71: "light snow",
    73: "snow",
    75: "heavy snow",
    77: "snow grains",
    80: "light showers",
    81: "showers",
    82: "heavy showers",
    85: "light snow showers",
    86: "heavy snow showers",
    95: "thunderstorm",
    96: "thunderstorm with hail",
    99: "thunderstorm with heavy hail",
}


def _count(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _days(n: int) -> str:
    return f"in {_count(n, 'day')}"


def _library_line(loans: list[BriefLoan]) -> str:
    if len(loans) == 1:
        days = loans[0].days_left
        when = "overdue" if days < 0 else "due today" if days == 0 else f"due {_days(days)}"
        return f"Library: 1 loan {when}."
    parts = [_count(len(loans), "loan")]
    overdue = sum(1 for x in loans if x.days_left < 0)
    today = sum(1 for x in loans if x.days_left == 0)
    upcoming = [x.days_left for x in loans if x.days_left > 0]
    if overdue:
        parts.append(f"{overdue} overdue")
    if today:
        parts.append(f"{today} due today")
    if upcoming:
        parts.append(f"next due {_days(min(upcoming))}")
    return f"Library: {', '.join(parts)}."


def render_brief_text(brief: BriefResult) -> str:
    """A short multi-line English summary (at most six lines); sections without data are omitted."""
    lines: list[str] = []
    if not (brief.events or brief.tasks_due or brief.tasks_overdue_count):
        lines.append("Today: nothing planned.")
    else:
        parts = [_count(len(brief.events), "event"), _count(len(brief.tasks_due), "task")]
        if brief.tasks_overdue_count:
            parts.append(f"{brief.tasks_overdue_count} overdue")
        lines.append(f"Today: {', '.join(parts)}.")
    if brief.weather is not None:
        condition = CONDITIONS.get(brief.weather.weather_code, "unknown conditions")
        lines.append(f"{round(brief.weather.temperature_c)} C, {condition}.")
    timed = [e for e in brief.events if e.time is not None]
    if timed:
        lines.append(f"First event {timed[0].time} {timed[0].title}.")
    all_day = [e.title for e in brief.events if e.time is None]
    if all_day:
        lines.append(f"All day: {', '.join(all_day)}.")
    if brief.library_due_soon:
        lines.append(_library_line(brief.library_due_soon))
    if brief.sections_missing:
        lines.append(f"No current data from: {', '.join(brief.sections_missing)}.")
    return "\n".join(lines)
