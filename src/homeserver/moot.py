"""Moot detector: spot open tasks the world has already finished.

Pure rules, no I/O. Each signal returns a Suggestion carrying a human reason, or None
when unsure. Titles are matched conservatively (Danish and English wording).
"""

import contextlib
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from homeserver.rhythms import normalise, titles_match

Signal = Literal["event_past", "loan_gone", "film_logged", "date_passed"]
PRIORITY: tuple[Signal, ...] = ("event_past", "loan_gone", "film_logged", "date_passed")

# Words that may surround an event name in a "go to it" task; anything else is ambiguous.
_EVENT_ACTIONS = frozenset(
    {
        "buy",
        "get",
        "book",
        "tickets",
        "ticket",
        "køb",
        "billet",
        "billetter",
        "bestil",
        "billetten",
        "til",
    }
)
_LOAN_TRIGGERS = frozenset({"return", "aflever", "afl"})
_LOAN_FILLER = frozenset(
    {
        "library",
        "book",
        "books",
        "bog",
        "bøger",
        "biblioteket",
        "bibliotek",
        "på",
        "on",
        "back",
        "til",
    }
)
_FILM_TRIGGERS = frozenset({"watch", "se", "see"})
_FILM_FILLER = frozenset({"film", "filmen", "movie", "the"})

_MONTHS = {
    "jan": 1, "january": 1, "januar": 1, "feb": 2, "february": 2, "februar": 2,
    "mar": 3, "march": 3, "marts": 3, "apr": 4, "april": 4, "may": 5, "maj": 5,
    "jun": 6, "june": 6, "juni": 6, "jul": 7, "july": 7, "juli": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "okt": 10, "october": 10, "oktober": 10,
    "nov": 11, "november": 11, "dec": 12, "december": 12,
}  # fmt: skip
_MON = "|".join(sorted(_MONTHS, key=len, reverse=True))
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DMY = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b")
_DM = re.compile(r"\b(\d{1,2})/(\d{1,2})\b(?![/.]\d)")
_D_MON = re.compile(rf"\b(\d{{1,2}})\.?\s*({_MON})\b\.?(?:\s+(\d{{4}}))?", re.IGNORECASE)
_MON_D = re.compile(
    rf"\b({_MON})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?", re.IGNORECASE
)
_YEARLESS_WINDOW_DAYS = 60


@dataclass(frozen=True)
class TaskInfo:
    id: str
    title: str


@dataclass(frozen=True)
class Event:
    title: str
    end: date  # last day of the event


@dataclass(frozen=True)
class Suggestion:
    task_id: str
    signal: Signal
    why: str


@dataclass(frozen=True)
class MootContext:
    today: date
    events: Sequence[Event] = ()
    loans: Sequence[str] | None = None  # None: loans unknown, never suggest from them
    diary: Sequence[str] = ()


def _fmt(d: date) -> str:
    return f"{d.day} {d:%b}"


def _words(title: str) -> list[str]:
    return re.sub(r"[^\w\s]", " ", title).split()


def _remainder(title: str, triggers: frozenset[str], filler: frozenset[str]) -> str | None:
    """Title left after the leading trigger verb and filler words, or None if no trigger."""
    words = _words(title)
    if not words or words[0].casefold() not in triggers:
        return None
    rest = [w for w in words[1:] if w.casefold() not in filler]
    return " ".join(rest) or None


def event_past(task: TaskInfo, events: Sequence[Event], today: date) -> Suggestion | None:
    task_tokens = normalise(task.title)
    matches: list[Event] = []
    for ev in events:
        tokens = normalise(ev.title)
        if tokens and tokens <= task_tokens and (task_tokens - tokens) <= _EVENT_ACTIONS:
            matches.append(ev)
    if not matches or any(ev.end >= today for ev in matches):
        return None
    ev = max(matches, key=lambda e: e.end)
    return Suggestion(task.id, "event_past", f"event '{ev.title}' ended {_fmt(ev.end)}")


def loan_gone(task: TaskInfo, loans: Sequence[str] | None) -> Suggestion | None:
    if loans is None:
        return None
    book = _remainder(task.title, _LOAN_TRIGGERS, _LOAN_FILLER)
    if book is None or not normalise(book):
        return None
    if any(titles_match(book, loan) or normalise(book) <= normalise(loan) for loan in loans):
        return None
    return Suggestion(task.id, "loan_gone", f"'{book}' is no longer on your library loans")


def film_logged(task: TaskInfo, diary: Sequence[str]) -> Suggestion | None:
    film = _remainder(task.title, _FILM_TRIGGERS, _FILM_FILLER)
    if film is None or not normalise(film):
        return None
    for logged in diary:
        if titles_match(film, logged):
            return Suggestion(task.id, "film_logged", f"'{logged}' is already in your film diary")
    return None


def _dates_in(title: str, today: date) -> list[tuple[date, bool]]:
    """Dates named in a title as (date, has_year)."""
    found: list[tuple[date, bool]] = []

    def add(y: int | None, m: int, d: int) -> None:
        with contextlib.suppress(ValueError):
            found.append((date(y or today.year, m, d), y is not None))

    for m in _ISO.finditer(title):
        add(int(m[1]), int(m[2]), int(m[3]))
    for m in _DMY.finditer(title):
        add(int(m[3]), int(m[2]), int(m[1]))
    for m in _DM.finditer(title):
        add(None, int(m[2]), int(m[1]))
    for m in _D_MON.finditer(title):
        add(int(m[3]) if m[3] else None, _MONTHS[m[2].casefold()], int(m[1]))
    for m in _MON_D.finditer(title):
        add(int(m[3]) if m[3] else None, _MONTHS[m[1].casefold()], int(m[2]))
    return found


def date_passed(task: TaskInfo, today: date) -> Suggestion | None:
    dates = _dates_in(task.title, today)
    if not dates:
        return None
    for d, has_year in dates:
        if d >= today:
            return None
        if not has_year and (today - d).days > _YEARLESS_WINDOW_DAYS:
            return None  # probably next year's date
    latest = max(d for d, _ in dates)
    return Suggestion(task.id, "date_passed", f"date {_fmt(latest)} in the title has passed")


def suggest(
    tasks: Sequence[TaskInfo], context: MootContext, kept_ids: Collection[str]
) -> Suggestion | None:
    """Best single suggestion by signal priority, then task order; kept tasks are skipped."""
    found: list[Suggestion] = []
    for t in tasks:
        if t.id in kept_ids:
            continue
        found += [
            s
            for s in (
                event_past(t, context.events, context.today),
                loan_gone(t, context.loans),
                film_logged(t, context.diary),
                date_passed(t, context.today),
            )
            if s
        ]
    return min(found, key=lambda s: PRIORITY.index(s.signal), default=None)
