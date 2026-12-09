"""Guest mode: when the tablets should hide private cards.

Two triggers: a manual switch (on/off, expiring at 04:00 local the next morning) and calendar
events whose title contains a keyword, active from one hour before the start until the end.
A manual choice wins over the calendar; "off" holds the calendar trigger back until it expires.
`guest_active` is pure; storage and the API live in `api/guest_mode.py`.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from homeserver.core.config import Settings
from homeserver.queries import list_events
from homeserver.sources.base import Record
from homeserver.store.repo import Repository

LEAD = timedelta(hours=1)
RESET_HOUR = 4
SOURCE = "guest_mode"
KIND = "manual"
EXTERNAL_ID = "current"
DAY_KIND = "guest_day"

Reason = Literal["manual", "calendar"]


@dataclass(frozen=True)
class ManualGuest:
    on: bool
    until: datetime


@dataclass(frozen=True)
class GuestEvent:
    title: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class GuestStatus:
    active: bool
    reason: Reason | None
    until: datetime | None


OFF = GuestStatus(False, None, None)


def parse_keywords(raw: str) -> tuple[str, ...]:
    return tuple(k for k in (p.strip().lower() for p in raw.split(",")) if k)


def default_until(now: datetime, tz: ZoneInfo) -> datetime:
    """The next 04:00 local time strictly after `now`, in UTC."""
    local = now.astimezone(tz)
    target = datetime.combine(local.date(), time(RESET_HOUR), tzinfo=tz)
    if target <= local:
        target = datetime.combine(local.date() + timedelta(days=1), time(RESET_HOUR), tzinfo=tz)
    return target.astimezone(UTC)


def guest_active(
    now: datetime,
    manual: ManualGuest | None,
    events: Sequence[GuestEvent],
    keywords: Sequence[str],
) -> GuestStatus:
    manual_live = manual is not None and now < manual.until
    if manual is not None and manual_live:
        return GuestStatus(True, "manual", manual.until) if manual.on else OFF
    words = [k.lower() for k in keywords if k]
    ends = [
        e.end
        for e in events
        if e.start - LEAD <= now < e.end and any(w in e.title.lower() for w in words)
    ]
    if not ends:
        return OFF
    return GuestStatus(True, "calendar", max(ends))


def load_manual(repo: Repository) -> ManualGuest | None:
    record = repo.latest_record(SOURCE, KIND)
    if record is None:
        return None
    try:
        return ManualGuest(
            bool(record.payload["on"]), datetime.fromisoformat(record.payload["until"])
        )
    except (KeyError, ValueError, TypeError):
        return None


def save_manual(repo: Repository, manual: ManualGuest, now: datetime) -> None:
    payload: dict[str, Any] = {"on": manual.on, "until": manual.until.isoformat()}
    repo.upsert_record(Record(SOURCE, KIND, EXTERNAL_ID, payload, now))


def _moment(text: str, tz: ZoneInfo) -> datetime:
    moment = datetime.fromisoformat(text)
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=tz)


def calendar_events(repo: Repository, settings: Settings, now: datetime) -> list[GuestEvent]:
    tz = ZoneInfo(settings.timezone)
    result = list_events(repo, settings, _Fixed(now))
    out: list[GuestEvent] = []
    if result is None:
        return out
    for e in result.events:
        try:
            out.append(GuestEvent(e.summary, _moment(e.start, tz), _moment(e.end, tz)))
        except ValueError:
            continue
    return out


class _Fixed:
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


def record_activation(repo: Repository, status: GuestStatus, now: datetime, tz: ZoneInfo) -> bool:
    """Note that guest mode was on today for this reason; once per local day and reason.

    The Hub data dashboard counts these rows. Returns True when a new row was written.
    """
    if not status.active or status.reason is None:
        return False
    local = now.astimezone(tz)
    day = local.date().isoformat()
    external_id = f"{day}:{status.reason}"
    day_start = datetime.combine(local.date(), time(0), tzinfo=tz)
    if any(r.external_id == external_id for r in repo.list_records(SOURCE, DAY_KIND, day_start)):
        return False
    payload = {"day": day, "reason": status.reason}
    repo.upsert_record(Record(SOURCE, DAY_KIND, external_id, payload, now))
    return True


def current_status(repo: Repository, settings: Settings, now: datetime) -> GuestStatus:
    status = guest_active(
        now,
        load_manual(repo),
        calendar_events(repo, settings, now),
        parse_keywords(settings.guest_keywords),
    )
    if record_activation(repo, status, now, ZoneInfo(settings.timezone)):
        repo.session.commit()
    return status
