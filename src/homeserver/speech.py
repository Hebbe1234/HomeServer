"""Turns the daily brief into text a speech synthesiser reads well (pure, deterministic).

Piper reads digits, clock times and units poorly, so everything is spelled out here: numbers,
"07:40" as "seven forty", "22:00-00:00" as "between ten at night and midnight", "C" as degrees,
"km/h" and dates. The result targets 60 to 90 seconds of speech (about 150 to 230 words).
"""

import re
from datetime import date

from homeserver.api.brief import Brief

MAX_WORDS = 220
MAX_SCHEDULE_ITEMS = 5

_ONES = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_TENS = ["_", "_", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_ORDINALS = [
    "_",
    "first",
    "second",
    "third",
    "fourth",
    "fifth",
    "sixth",
    "seventh",
    "eighth",
    "ninth",
    "tenth",
    "eleventh",
    "twelfth",
    "thirteenth",
    "fourteenth",
    "fifteenth",
    "sixteenth",
    "seventeenth",
    "eighteenth",
    "nineteenth",
    "twentieth",
    "twenty-first",
    "twenty-second",
    "twenty-third",
    "twenty-fourth",
    "twenty-fifth",
    "twenty-sixth",
    "twenty-seventh",
    "twenty-eighth",
    "twenty-ninth",
    "thirtieth",
    "thirty-first",
]
_WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]


def number_words(n: int) -> str:
    """0 -> "zero", -3 -> "minus three", 1250 -> "one thousand two hundred and fifty"."""
    if n < 0:
        return f"minus {number_words(-n)}"
    if n < 20:
        return _ONES[n]
    if n < 100:
        tens, ones = divmod(n, 10)
        return _TENS[tens] + (f"-{_ONES[ones]}" if ones else "")
    if n < 1000:
        hundreds, rest = divmod(n, 100)
        return f"{_ONES[hundreds]} hundred" + (f" and {number_words(rest)}" if rest else "")
    if n < 1_000_000:
        thousands, rest = divmod(n, 1000)
        text = f"{number_words(thousands)} thousand"
        if rest:
            text += f" and {number_words(rest)}" if rest < 100 else f" {number_words(rest)}"
        return text
    return " ".join(number_words(int(d)) for d in str(n))  # too big to be useful: digit by digit


def time_words(hour: int, minute: int) -> str:
    """7:40 -> "seven forty", 22:00 -> "ten at night", 0:00 -> "midnight", 12:00 -> "noon"."""
    if hour == 0 and minute == 0:
        return "midnight"
    if hour == 12 and minute == 0:
        return "noon"
    clock = hour % 12 or 12
    if minute == 0:
        said = f"{_ONES[clock]} o'clock" if 5 <= hour < 12 else _ONES[clock]
    elif minute < 10:
        said = f"{_ONES[clock]} oh {_ONES[minute]}"
    else:
        said = f"{_ONES[clock]} {number_words(minute)}"
    if hour < 5 or hour >= 22:
        return f"{said} at night"
    if 12 <= hour < 18:
        return f"{said} in the afternoon"
    if hour >= 18:
        return f"{said} in the evening"
    return said


def date_words(day: date) -> str:
    return f"{_WEEKDAYS[day.weekday()]}, the {_ORDINALS[day.day]} of {_MONTHS[day.month - 1]}"


_TIME = r"(\d{1,2}):(\d{2})"
_RANGE_RE = re.compile(rf"\b{_TIME}\s*[-\u2013]\s*{_TIME}\b")
_TIME_RE = re.compile(rf"\b{_TIME}\b")
_DEGREES_RE = re.compile(r"(-?\d+(?:\.\d+)?)\s*(?:\u00b0\s*)?C\b")
_MIN_RE = re.compile(r"\b(\d+) min\b")
_PLUS_RE = re.compile(r"\+(\d+)")
_NUMBER_RE = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?")


def _hm(h: str, m: str) -> str:
    return time_words(int(h), int(m))


def _spell_number(raw: str) -> str:
    whole, _, frac = raw.partition(".")
    text = number_words(int(whole))
    if whole.startswith("-") and int(whole) == 0:
        text = "minus zero"
    if frac:
        text += " point " + " ".join(_ONES[int(d)] for d in frac)
    return text


def speakable(text: str) -> str:
    """Expand times, units and numbers in one line of brief text; other words stay as they are."""
    out = _RANGE_RE.sub(lambda m: f"between {_hm(m[1], m[2])} and {_hm(m[3], m[4])}", text)
    out = _TIME_RE.sub(lambda m: _hm(m[1], m[2]), out)
    out = _DEGREES_RE.sub(lambda m: f"{m[1]} degrees", out)
    out = _MIN_RE.sub(lambda m: f"{m[1]} {'minute' if m[1] == '1' else 'minutes'}", out)
    out = out.replace("km/h", "kilometres per hour")
    out = _PLUS_RE.sub(lambda m: m[1], out)
    out = _NUMBER_RE.sub(lambda m: _spell_number(m[0]), out)
    out = out.replace("(", ", ").replace(")", ",").replace("&", " and ")
    out = re.sub(r"\s+,", ",", out)
    out = re.sub(r",\s*([.,])", r"\1", out)
    out = re.sub(r"\s+", " ", out).strip().rstrip(",")
    if out and out[-1] not in ".!?":
        out += "."
    return out


def _schedule_line(time: str | None, title: str, kind: str) -> str:
    what = f"task, {title}" if kind == "task" else title
    return f"{time} {what}" if time else (f"{what}, all day" if kind == "event" else what)


def speakable_brief(brief: Brief) -> str:
    """The spoken script for one brief. Over MAX_WORDS the lowest-priority parts drop first."""
    greeting = f"Good morning. Today is {date_words(brief.date)}."
    sections = brief.sections
    lead = [speakable(sections.lead)]

    weather: list[str] = []
    w = sections.weather
    if w is not None:
        line = f"Right now it is {w.temperature_c:g} C, {w.condition}"
        if w.high_c is not None and w.low_c is not None:
            line += f". Today the high is {round(w.high_c)} C and the low {round(w.low_c)} C"
        if w.wind_kmh is not None:
            line += f". Wind {round(w.wind_kmh)} km/h"
        if w.hint == "umbrella":
            line += ". Take an umbrella"
        elif w.hint == "warm":
            line += ". Dress warm"
        weather.append(speakable(line))

    schedule: list[str] = []
    entries = sections.schedule
    if entries:
        schedule.append("On your schedule today.")
        for e in entries[:MAX_SCHEDULE_ITEMS]:
            schedule.append(speakable(_schedule_line(e.time, e.title, e.kind)))
        if len(entries) > MAX_SCHEDULE_ITEMS:
            more = len(entries) - MAX_SCHEDULE_ITEMS
            schedule.append(speakable(f"And {more} more."))

    heads_up = [speakable(h) for h in sections.heads_up]
    missing = (
        [speakable(f"I have no current data from {', '.join(brief.sections_missing)}.")]
        if brief.sections_missing
        else []
    )
    closing = ["That is all. Have a good day."]

    # Lowest priority first: the later heads-up lines (power, sky), then missing data.
    def build() -> str:
        return " ".join([greeting, *lead, *weather, *schedule, *heads_up, *missing, *closing])

    while len(build().split()) > MAX_WORDS and (heads_up or missing or len(schedule) > 2):
        if missing:
            missing.pop()
        elif heads_up:
            heads_up.pop()
        else:
            schedule.pop()
    return build()
