"""The Hub calendar feed (RFC 5545): hub-derived facts as VEVENTs a phone can subscribe to.

Pure: records in, text out. The route (`api/feed.py`) gathers the records and caches the result.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from datetime import tzinfo as TzInfo
from zoneinfo import ZoneInfo

PRODID = "-//HomeServer//Hub calendar//EN"
CALENDAR_NAME = "Hub"
UID_DOMAIN = "homeserver"
DUE_HOUR = 9  # a loan is due "during the day"; the event sits at 09:00 home time
DUE_MINUTES = 30
DUE_ALARM = "-PT15H"  # 18:00 the evening before
REFRESH = "PT15M"
MAX_OCTETS = 75


@dataclass(frozen=True)
class FeedBirthday:
    person_id: int
    name: str
    date: date  # the next time it is observed
    turning: int | None


@dataclass(frozen=True)
class FeedGoal:
    id: int
    name: str
    end: date  # last day of the goal period (inclusive)


@dataclass(frozen=True)
class FeedLoan:
    id: str
    title: str
    due: date


@dataclass(frozen=True)
class FeedReservation:
    id: str
    title: str
    pickup_by: date


@dataclass(frozen=True)
class FeedTripwire:
    id: int
    text: str
    fired_on: date  # local day it fired


@dataclass(frozen=True)
class FeedPencil:
    task_id: str
    title: str
    start: datetime
    end: datetime


def escape_text(value: str) -> str:
    """Escape a TEXT value: backslash, semicolon, comma and newlines."""
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def fold_line(line: str) -> str:
    """Fold a content line to at most 75 octets per physical line, never splitting a character."""
    if len(line.encode()) <= MAX_OCTETS:
        return line
    parts: list[str] = []
    current = ""
    limit = MAX_OCTETS
    for char in line:
        if len((current + char).encode()) > limit:
            parts.append(current)
            current = ""
            limit = MAX_OCTETS - 1  # the leading space counts
        current += char
    parts.append(current)
    return "\r\n ".join(parts)


def _day(d: date) -> str:
    return d.strftime("%Y%m%d")


def _utc(moment: datetime) -> str:
    return moment.astimezone(ZoneInfo("UTC")).strftime("%Y%m%dT%H%M%SZ")


def _all_day(uid: str, stamp: str, day: date, summary: str) -> list[str]:
    return [
        "BEGIN:VEVENT",
        f"UID:{uid}@{UID_DOMAIN}",
        f"DTSTAMP:{stamp}",
        f"DTSTART;VALUE=DATE:{_day(day)}",
        f"DTEND;VALUE=DATE:{_day(day + timedelta(days=1))}",
        f"SUMMARY:{escape_text(summary)}",
        "TRANSP:TRANSPARENT",
        "END:VEVENT",
    ]


def _with_title(label: str, title: str, include_titles: bool) -> str:
    return f"{label}: {title}" if include_titles else label


def build_calendar(
    now: datetime,
    tz: TzInfo,
    *,
    birthdays: list[FeedBirthday],
    goals: list[FeedGoal],
    loans: list[FeedLoan],
    reservations: list[FeedReservation],
    include_titles: bool,
    gift_nudge_days: int,
    tripwires: Sequence[FeedTripwire] = (),
    pencilled: Sequence[FeedPencil] = (),
) -> str:
    """The calendar as CRLF-terminated text. Library titles appear only if `include_titles`."""
    stamp = _utc(now)
    today = now.astimezone(tz).date()
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{CALENDAR_NAME}",
        f"REFRESH-INTERVAL;VALUE=DURATION:{REFRESH}",
        f"X-PUBLISHED-TTL:{REFRESH}",
    ]
    for b in birthdays:
        summary = f"{b.name}'s birthday" + (f" ({b.turning})" if b.turning is not None else "")
        lines += _all_day(f"birthday-{b.person_id}-{b.date.year}", stamp, b.date, summary)
        nudge_day = b.date - timedelta(days=gift_nudge_days)
        if gift_nudge_days > 0 and nudge_day >= today:
            lines += _all_day(
                f"gift-{b.person_id}-{b.date.year}", stamp, nudge_day, f"Buy a gift for {b.name}"
            )
    for g in goals:
        lines += _all_day(f"goal-{g.id}", stamp, g.end, f"Goal ends: {g.name}")
    for loan in loans:
        start = datetime.combine(loan.due, time(DUE_HOUR), tzinfo=tz)
        lines += [
            "BEGIN:VEVENT",
            f"UID:loan-{loan.id}-{_day(loan.due)}@{UID_DOMAIN}",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{_utc(start)}",
            f"DTEND:{_utc(start + timedelta(minutes=DUE_MINUTES))}",
            f"SUMMARY:{escape_text(_with_title('Library: loan due', loan.title, include_titles))}",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            "DESCRIPTION:Library loan due",
            f"TRIGGER:{DUE_ALARM}",
            "END:VALARM",
            "END:VEVENT",
        ]
    for r in reservations:
        label = _with_title("Library: reservation ready", r.title, include_titles)
        lines += _all_day(f"reservation-{r.id}", stamp, r.pickup_by, label)
    for t in tripwires:
        label = _with_title("You asked me to watch", t.text, include_titles)
        lines += _all_day(f"tripwire-{t.id}-{_day(t.fired_on)}", stamp, t.fired_on, label)
    for p in pencilled:
        lines += [
            "BEGIN:VEVENT",
            f"UID:pencil-{p.task_id}@{UID_DOMAIN}",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{_utc(p.start)}",
            f"DTEND:{_utc(p.end)}",
            f"SUMMARY:{escape_text(_with_title('Pencilled', p.title, include_titles))}",
            "STATUS:TENTATIVE",
            "TRANSP:TRANSPARENT",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "".join(fold_line(line) + "\r\n" for line in lines)


EVENT_DEFAULT_LENGTH = timedelta(hours=2)  # an event without an end time is shown as this long


def _local(moment: datetime, tz: TzInfo) -> str:
    return moment.astimezone(tz).strftime("%Y%m%dT%H%M%S")


def build_event_ics(
    now: datetime,
    tz: TzInfo,
    *,
    uid: str,
    summary: str,
    start: datetime,
    end: datetime | None,
    location: str | None,
    url: str | None,
) -> str:
    """One event as a stand-alone iCalendar file (CRLF-terminated), times in the home zone."""
    zone = getattr(tz, "key", None)
    tzid = f";TZID={zone}" if zone else ""
    stop = end if end is not None and end > start else start + EVENT_DEFAULT_LENGTH
    if zone:
        starts, stops = _local(start, tz), _local(stop, tz)
    else:
        tzid, starts, stops = "", _utc(start), _utc(stop)
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{uid}@{UID_DOMAIN}",
        f"DTSTAMP:{_utc(now)}",
        f"DTSTART{tzid}:{starts}",
        f"DTEND{tzid}:{stops}",
        f"SUMMARY:{escape_text(summary)}",
    ]
    if location:
        lines.append(f"LOCATION:{escape_text(location)}")
    if url:
        lines.append(f"URL:{url}")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "".join(fold_line(line) + "\r\n" for line in lines)
