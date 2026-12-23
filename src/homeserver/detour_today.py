"""Detour price (#1553): today's errands that are almost free on the drive home.

The `detour` source stores one record per place per day (the extra drive time of going via the
place); this module matches the open errand tasks to places and applies the rule at read time.
Fail-closed: anything that goes wrong gives an empty list, never an error.
"""

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.daykind import DayKind, day_kind, known_holidays
from homeserver.queries import get_tasks
from homeserver.sources.detour.matcher import find_place
from homeserver.sources.detour.rule import Place, detour_rule, group_places
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

SOURCE = "detour"
KIND = "detour"


@dataclass(frozen=True)
class ErrandPlace:
    norm_name: str
    place: Place
    tasks: list[str]


@dataclass(frozen=True)
class DetourStop:
    place: str
    tasks: list[str]
    extra_minutes: float
    stop: list[str]  # every shown place within ~150 m of this one (itself included): one stop


def record_id(day: date, norm_name: str) -> str:
    return f"{day.isoformat()}|{norm_name}"


def is_work_day(repo: Repository, day: date) -> bool:
    return day_kind(day, known_holidays(repo.session, day, day)) == DayKind.WORKDAY


def errand_places(repo: Repository, settings: Settings, clock: Clock) -> list[ErrandPlace]:
    """Open errand tasks that name a known place, one entry per place (task order kept)."""
    tasks = get_tasks(repo, settings, clock)
    if tasks is None:
        return []
    label = settings.pocket_errand_label.casefold()
    hidden = settings.todoist_hidden_label.casefold()
    known = repo.known_place_names()
    by_place: dict[str, list[str]] = {}
    for t in tasks.tasks:
        labels = {x.casefold() for x in t.labels}
        if not label or label not in labels or (hidden and hidden in labels):
            continue
        norm = find_place(t.content, known)
        if norm is not None:
            by_place.setdefault(norm, []).append(t.content)
    found = []
    for norm, titles in by_place.items():
        row = repo.get_place(norm)
        if row is not None and row.lat is not None and row.lon is not None:
            found.append(ErrandPlace(norm, Place(row.name, row.lat, row.lon), titles))
    return found


def _load_detours(repo: Repository, settings: Settings, clock: Clock) -> list[DetourStop]:
    now = clock.now().astimezone(ZoneInfo(settings.timezone))
    if not is_work_day(repo, now.date()):
        return []
    since = clock.now() - timedelta(days=1)
    today = {r.external_id: r for r in repo.list_records(SOURCE, KIND, since)}
    shown: list[tuple[ErrandPlace, float]] = []
    for errand in errand_places(repo, settings, clock):
        record = today.get(record_id(now.date(), errand.norm_name))
        if record is None:
            continue
        extra = int(record.payload["extra_seconds"])
        if detour_rule(extra, True, now, settings.detour_threshold_minutes):
            shown.append((errand, extra / 60))
    by_name = {e.place.name: (e, minutes) for e, minutes in shown}
    out = []
    for group in group_places([e.place for e, _ in shown]):
        names = [p.name for p in group]
        for name in names:
            errand, minutes = by_name[name]
            out.append(DetourStop(name, errand.tasks, round(minutes, 1), names))
    return out


def get_detours(repo: Repository, settings: Settings, clock: Clock) -> list[DetourStop]:
    try:
        return _load_detours(repo, settings, clock)
    except Exception:
        logger.warning("detour: could not load today's detours", exc_info=True)
        return []


def detour_line(stops: list[DetourStop]) -> str | None:
    """One brief line about the cheapest detour; None when there is none."""
    if not stops:
        return None
    best = min(stops, key=lambda s: (s.extra_minutes, s.place))
    errands = sum(len(s.tasks) for s in stops if s.place in best.stop)
    minutes = round(best.extra_minutes)
    errand_text = "1 errand" if errands == 1 else f"{errands} errands"
    return f"Detour: {best.place} +{minutes} min on the drive home, {errand_text} in one stop."


def get_detour_line(repo: Repository, settings: Settings, clock: Clock) -> str | None:
    return detour_line(get_detours(repo, settings, clock))
