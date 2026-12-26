"""Will a library loan be finished before it is due? Pace from finished StoryGraph books.

Pure functions; the query layer feeds them StoryGraph records and today's date.
"""

import math
import re
import statistics
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

PACE_SAMPLE = 8
PACE_MIN_SAMPLE = 3
Verdict = Literal["on_pace", "behind", "unknown"]
_RANGE = re.compile(r"(\d{4})/(\d{2})/(\d{2})\s*-\s*(\d{4})/(\d{2})/(\d{2})")


@dataclass(frozen=True)
class FinishedBook:
    start: date | None
    finish: date | None
    pages: int | None


@dataclass(frozen=True)
class LoanForecast:
    verdict: Verdict
    finish_date: date | None = None
    slack_days: int | None = None  # due date minus forecast finish date
    renew_by: date | None = None  # set when behind
    pace_pages_per_day: float | None = None
    progress_known: bool = False  # False: forecast assumes the whole book is still ahead


def parse_dates_read(text: str | None) -> tuple[date, date] | None:
    """Start and finish of the latest 'YYYY/MM/DD-YYYY/MM/DD' range in StoryGraph's Dates Read."""
    ranges = _RANGE.findall(text or "")
    if not ranges:
        return None
    y1, m1, d1, y2, m2, d2 = (int(x) for x in ranges[-1])
    try:
        return date(y1, m1, d1), date(y2, m2, d2)
    except ValueError:
        return None


def reading_pace(
    books: list[FinishedBook], last_n: int = PACE_SAMPLE, min_sample: int = PACE_MIN_SAMPLE
) -> float | None:
    """Median pages per day over the last `last_n` finished books with start, finish and pages."""
    usable = [
        b
        for b in books
        if b.start is not None
        and b.finish is not None
        and b.pages is not None
        and b.pages > 0
        and b.finish >= b.start
    ]
    usable.sort(key=lambda b: b.finish or date.min, reverse=True)
    sample = usable[:last_n]
    if len(sample) < min_sample:
        return None
    return statistics.median(
        (b.pages or 0) / max((b.finish - b.start).days, 1)  # type: ignore[operator]
        for b in sample
    )


def forecast_loan(
    pace: float | None,
    pages_left: int | None,
    progress_known: bool,
    due: date,
    today: date,
) -> LoanForecast:
    """`pages_left` is None when the page count is unknown."""
    if pace is None or pace <= 0 or pages_left is None:
        return LoanForecast("unknown", pace_pages_per_day=pace, progress_known=progress_known)
    finish = today + timedelta(days=math.ceil(max(pages_left, 0) / pace))
    slack = (due - finish).days
    behind = slack < 0
    return LoanForecast(
        "behind" if behind else "on_pace",
        finish_date=finish,
        slack_days=slack,
        renew_by=due if behind else None,
        pace_pages_per_day=pace,
        progress_known=progress_known,
    )


def _pages(payload: dict[str, Any]) -> int | None:
    value = payload.get("pages")
    return value if isinstance(value, int) and value > 0 else None


def finished_books(payloads: list[dict[str, Any]]) -> list[FinishedBook]:
    out: list[FinishedBook] = []
    for p in payloads:
        if p.get("read_status") != "read":
            continue
        span = parse_dates_read(p.get("dates_read"))
        out.append(FinishedBook(span[0] if span else None, span[1] if span else None, _pages(p)))
    return out


def _norm(title: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", title.casefold()).split())


def pages_left(payloads: list[dict[str, Any]], title: str) -> tuple[int | None, bool]:
    """(pages left, whether progress is known) for a loan title via the StoryGraph match."""
    key = _norm(title)
    matches = [p for p in payloads if _norm(str(p.get("title", ""))) == key and _pages(p)]
    if not matches:
        return None, False
    reading = [p for p in matches if p.get("read_status") == "currently-reading"]
    p = (reading or matches)[0]
    total = _pages(p) or 0
    if not reading:
        return total, False
    done = p.get("progress_pages")
    percent = p.get("progress_percent")
    if isinstance(done, int) and 0 <= done <= total:
        return total - done, True
    if isinstance(percent, (int, float)) and 0 <= percent <= 100:
        return math.ceil(total * (1 - percent / 100)), True
    return total, False


def on_storygraph(payloads: list[dict[str, Any]], title: str) -> bool:
    """Whether a StoryGraph book (any shelf) matches a library loan title.

    Equal after normalising, equal before a ":" subtitle, or one is a word-wise prefix of the
    other with two or more words in the shorter, so "Dune" does not match "Dune Messiah".
    """
    key = _norm(title).split()
    head = _norm(title.split(":")[0]).split()
    for p in payloads:
        raw = str(p.get("title", ""))
        other = _norm(raw).split()
        if not other:
            continue
        if key == other or (head and head == _norm(raw.split(":")[0]).split()):
            return True
        short, long = sorted((key, other), key=len)
        if len(short) >= 2 and long[: len(short)] == short:
            return True
    return False
