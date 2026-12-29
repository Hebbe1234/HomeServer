"""Plain-text rendering of the daily brief (deterministic, no LLM)."""

from collections.abc import Sequence
from datetime import date

from homeserver.dossier import Dossier
from homeserver.horizon import Horizon
from homeserver.queries import BriefLoan, BriefResult, BriefWeather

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


MAX_ITEMS = 5


def _items(brief: BriefResult) -> list[str]:
    """Timed events first, then all-day events, then tasks due."""
    timed = sorted((e for e in brief.events if e.time is not None), key=lambda e: str(e.time))
    items = [f"{e.time} {e.title}" for e in timed]
    items += [f"{e.title} (all day)" for e in brief.events if e.time is None]
    items += [f"{t.title} (due {t.time})" if t.time else t.title for t in brief.tasks_due]
    return items


def _lead(brief: BriefResult) -> str:
    n = brief.tasks_overdue_count
    if n:
        return f"{_count(n, 'task')} overdue."
    late = [x for x in brief.library_due_soon if x.days_left < 0]
    today = [x for x in brief.library_due_soon if x.days_left == 0]
    if late or today:
        loan = min(late, key=lambda x: x.days_left) if late else today[0]
        return f"Library: {loan.title} {'overdue' if late else 'due today'}."
    timed = sorted((e for e in brief.events if e.time is not None), key=lambda e: str(e.time))
    if timed:
        return f"First up: {timed[0].time} {timed[0].title}."
    if brief.tasks_due:
        return f"{_count(len(brief.tasks_due), 'task')} due today."
    return "Nothing planned today."


MAX_DOSSIER_LINES = 2


def _ago(days: int) -> str:
    if days < 14:
        return "today" if days <= 0 else "yesterday" if days == 1 else f"{days} days ago"
    if days < 100:
        return f"{days // 7} weeks ago"
    return f"{days // 30} months ago"


def _dossier_line(title: str, dossier: Dossier) -> tuple[int, str] | None:
    """(informativeness, line) for one event, or None when nothing is worth knowing."""
    parts: list[str] = []
    score = 0
    if dossier.previous is not None:
        parts.append(f"last time {_ago(dossier.previous.days_ago)}")
        score += 1
    if dossier.birthday is not None:
        b = dossier.birthday
        when = "on the day" if b.days_after_event == 0 else f"{_days(b.days_after_event)} after"
        parts.append(f"{b.name}'s birthday {when}")
        score += 2
    if not parts:
        return None
    return score, f"{title}: {'; '.join(parts)}"


def dossier_lines(
    candidates: Sequence[tuple[str, Dossier]], limit: int = MAX_DOSSIER_LINES
) -> list[str]:
    """One line for each of the (at most `limit`) events with the most informative dossier.

    Only the previous-occurrence and birthday sections count; ties keep the given (time) order.
    """
    scored = [x for t, d in candidates if (x := _dossier_line(t, d)) is not None]
    best = sorted(range(len(scored)), key=lambda i: (-scored[i][0], i))[:limit]
    return [scored[i][1] for i in sorted(best)]


def horizon_line(horizon: Horizon | None) -> str | None:
    """ "Next up: ..." or the empty-horizon sentence; None without calendar data."""
    if horizon is None:
        return None
    if horizon.empty or horizon.next is None:
        return "Nothing planned to look forward to."
    item = horizon.next
    when = "today" if item.days_until == 0 else _days(item.days_until)
    return f"Next up: {item.title} {when}."


SUNDAY = 6
MAX_LINES = 6
HINTS = {"umbrella": "Take an umbrella.", "warm": "Dress warm."}


def _weather_line(w: BriefWeather) -> str:
    condition = CONDITIONS.get(w.weather_code, "unknown conditions")
    line = f"{round(w.temperature_c)} C"
    if w.high_c is not None and w.low_c is not None:
        line += f" (high {round(w.high_c)}, low {round(w.low_c)})"
    line += f", {condition}"
    if w.wind_kmh is not None:
        line += f", wind {round(w.wind_kmh)} km/h"
    line += "."
    if w.hint is not None:
        line += f" {HINTS[w.hint]}"
    return line


def _birthday_line(brief: BriefResult) -> str:
    parts = [
        f"{b.name} {'today' if b.days_until == 0 else _days(b.days_until)}" for b in brief.birthdays
    ]
    return f"Birthday: {', '.join(parts)}."


def unblock_line(total: str, count: int, today: date) -> str | None:
    """The Sunday Unblock desk line from the desk's total line; None on other days or when empty."""
    if today.weekday() != SUNDAY or count <= 0:
        return None
    return f"Waiting on you: {total}."


def parcel_line(labels: Sequence[str]) -> str | None:
    """The line for parcels out for delivery (their labels, possibly empty); None when none."""
    if not labels:
        return None
    if len(labels) == 1:
        suffix = f": {labels[0]}" if labels[0] else ""
        return f"Parcel out for delivery today{suffix}."
    named = ", ".join(x for x in labels if x)
    suffix = f": {named}" if named else ""
    return f"{len(labels)} parcels out for delivery today{suffix}."


def brief_lead(brief: BriefResult) -> str:
    """The one-sentence lead (also the first line of the text)."""
    return _lead(brief)


def brief_schedule(brief: BriefResult) -> list[tuple[str | None, str, str]]:
    """(time, title, kind) for events then tasks due today; kind is "event" or "task"."""
    timed = sorted((e for e in brief.events if e.time is not None), key=lambda e: str(e.time))
    rows = [(e.time, e.title, "event") for e in timed]
    rows += [(None, e.title, "event") for e in brief.events if e.time is None]
    rows += [(t.time, t.title, "task") for t in brief.tasks_due]
    return rows


def _heads_up(brief: BriefResult) -> list[tuple[float, str]]:
    """Other-source lines with their drop priority (higher is dropped first)."""
    out: list[tuple[float, str]] = []
    if brief.commute is not None:
        out.append(
            (3, f"Commute: about {brief.commute.minutes} min before {brief.commute.before}.")
        )
    if brief.tripwires:
        out.append((0.5, f"You asked me to watch: {'; '.join(brief.tripwires)}."))
    if brief.birthdays:
        out.append((1, _birthday_line(brief)))
    for line in brief.dossier_lines[:MAX_DOSSIER_LINES]:
        out.append((3.5, f"Tomorrow, {line}."))
    if (hline := horizon_line(brief.horizon)) is not None:
        out.append((3.2, hline))
    if brief.library_due_soon:
        out.append((2, _library_line(brief.library_due_soon)))
    for renew_line in brief.library_renew:
        out.append((2.2, renew_line))
    if brief.errand_walk is not None:
        out.append((2.5, brief.errand_walk))
    if brief.detour is not None:
        out.append((2.6, brief.detour))
    if brief.library_event is not None:
        out.append((3.8, brief.library_event))
    if brief.unblock is not None:
        out.append((2.8, brief.unblock))
    if brief.parcels is not None:
        out.append((2.1, brief.parcels))
    if brief.sky is not None:
        out.append((5, brief.sky))
    if brief.unusual is not None:
        out.append((4.8, brief.unusual))
    if brief.power is not None:
        text = f"Power: cheapest {brief.power.cheapest_start}-{brief.power.cheapest_end}."
        if brief.power.expensive_now:
            text += " Expensive right now."
        out.append((4, text))
    return out


def brief_heads_up(brief: BriefResult) -> list[str]:
    """Commute, birthday, library, power and sky lines (uncapped, in display order)."""
    return [text for _, text in _heads_up(brief)]


def render_brief_text(brief: BriefResult) -> str:
    """A short multi-line English summary (at most six lines); sections without data are omitted.

    Over the cap, the lowest-priority lines go first: sky, power, commute, library,
    birthdays.
    """
    # (priority, text); a higher priority number is dropped first; None is never dropped.
    lines: list[tuple[float | None, str]] = [(None, _lead(brief))]
    if brief.weather is not None:
        lines.append((None, _weather_line(brief.weather)))
    items = _items(brief)
    if items:
        shown = items[:MAX_ITEMS]
        if len(items) > MAX_ITEMS:
            shown.append(f"+{len(items) - MAX_ITEMS} more")
        lines.append((None, f"Today: {', '.join(shown)}."))
    lines += _heads_up(brief)
    if brief.sections_missing:
        lines.append((0, f"No current data from: {', '.join(brief.sections_missing)}."))
    while len(lines) > MAX_LINES:
        drop = max(
            (i for i, (p, _) in enumerate(lines) if p is not None), key=lambda i: lines[i][0] or 0
        )
        del lines[drop]
    return "\n".join(text for _, text in lines)
