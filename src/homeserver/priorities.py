"""Revealed priorities: a rulebook of life areas and the hours that went to each.

The rulebook is a YAML file (`HOMESERVER_PRIORITIES_FILE`, blank = feature off):

    areas:
      work:
        keywords: [standup, meeting]   # matched case-insensitively inside the text
        todoist_labels: [job]          # matched case-insensitively against the task's labels
        goal_ids: [3]                  # goals this area serves (optional)
        private: true                  # optional; the area never appears in any output

Matching order: areas are tried in the order they are written in the file and the first area
that matches wins, so put the specific areas above the broad ones. Private areas take part in
the ordering (so their time is not misfiled) but vanish from the result, including from
`unmapped`.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

import yaml

_AREA_KEYS = {"keywords", "todoist_labels", "goal_ids", "private"}


class RulebookError(ValueError):
    """The priorities file is unusable; the message says what to fix."""


@dataclass(frozen=True)
class Area:
    name: str
    keywords: tuple[str, ...]
    todoist_labels: tuple[str, ...]
    goal_ids: tuple[int, ...]
    private: bool


@dataclass(frozen=True)
class Rulebook:
    areas: tuple[Area, ...]

    def check_goal_ids(self, known: Iterable[int]) -> None:
        """Raise RulebookError when an area points at a goal that does not exist."""
        known_ids = set(known)
        for area in self.areas:
            missing = [g for g in area.goal_ids if g not in known_ids]
            if missing:
                raise RulebookError(
                    f"priorities: area {area.name!r} refers to unknown goal id(s) "
                    f"{', '.join(map(str, missing))}"
                )


@dataclass(frozen=True)
class CompletedTask:
    content: str
    labels: tuple[str, ...]
    duration_minutes: int | None


class TimedEvent(Protocol):
    @property
    def summary(self) -> str: ...
    @property
    def start(self) -> str: ...
    @property
    def end(self) -> str: ...
    @property
    def all_day(self) -> bool: ...


@dataclass(frozen=True)
class AreaHours:
    hours: dict[str, float]  # public areas with time only
    unmapped_hours: float
    goal_linked_hours: float
    tasks_without_hours: int  # completed tasks (not private) with no duration


def _str_list(value: object, where: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(x, str) and x.strip() for x in value):
        raise RulebookError(f"priorities: {where} must be a list of non-empty text values")
    return tuple(x.strip() for x in value)


def _parse_area(name: str, raw: object) -> Area:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise RulebookError(f"priorities: area {name!r} must be a mapping")
    unknown = set(raw) - _AREA_KEYS
    if unknown:
        raise RulebookError(
            f"priorities: area {name!r} has unknown key(s) {', '.join(sorted(map(str, unknown)))}"
        )
    ids = raw.get("goal_ids") or []
    if not isinstance(ids, list) or not all(
        isinstance(i, int) and not isinstance(i, bool) for i in ids
    ):
        raise RulebookError(f"priorities: area {name!r} goal_ids must be a list of numbers")
    private = raw.get("private", False)
    if not isinstance(private, bool):
        raise RulebookError(f"priorities: area {name!r} private must be true or false")
    return Area(
        name=name,
        keywords=_str_list(raw.get("keywords"), f"area {name!r} keywords"),
        todoist_labels=_str_list(raw.get("todoist_labels"), f"area {name!r} todoist_labels"),
        goal_ids=tuple(ids),
        private=private,
    )


def parse_rulebook(text: str) -> Rulebook:
    """Parse the YAML text. Blank text is an empty rulebook; anything malformed raises."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise RulebookError(f"priorities: not valid YAML ({type(exc).__name__})") from None
    if data is None:
        return Rulebook(areas=())
    if not isinstance(data, dict) or set(data) - {"areas"}:
        raise RulebookError("priorities: the top level must be a single 'areas:' mapping")
    areas = data.get("areas")
    if areas is None:
        return Rulebook(areas=())
    if not isinstance(areas, dict):
        raise RulebookError("priorities: 'areas' must be a mapping of area name to rules")
    return Rulebook(areas=tuple(_parse_area(str(n), r) for n, r in areas.items()))


def load_rulebook(path: str | None) -> Rulebook | None:
    """Read the file at `path`; blank or None means the feature is off (returns None)."""
    if path is None or not path.strip():
        return None
    try:
        text = Path(path.strip()).read_text(encoding="utf-8")
    except OSError as exc:
        raise RulebookError(f"priorities: cannot read {path.strip()} ({exc.strerror})") from None
    try:
        return parse_rulebook(text)
    except RulebookError as exc:
        raise RulebookError(f"{exc} (file {path.strip()})") from None


def _match(area_texts: Sequence[str], labels: Iterable[str], rulebook: Rulebook) -> Area | None:
    texts = [t.casefold() for t in area_texts]
    lowered = {label.casefold() for label in labels}
    for area in rulebook.areas:
        if any(k.casefold() in t for k in area.keywords for t in texts):
            return area
        if any(label.casefold() in lowered for label in area.todoist_labels):
            return area
    return None


def _event_hours(event: TimedEvent) -> float | None:
    if event.all_day:
        return None
    try:
        start = datetime.fromisoformat(event.start)
        end = datetime.fromisoformat(event.end)
    except ValueError:
        return None
    seconds = (end - start).total_seconds()
    return seconds / 3600 if seconds > 0 else None


def hours_per_area(
    events: Iterable[TimedEvent],
    completed_tasks: Iterable[CompletedTask],
    rulebook: Rulebook,
) -> AreaHours:
    """Hours per public area, unmapped hours and goal-linked hours.

    Timed events count their duration (all-day events are ignored); tasks count their duration
    when they have one, otherwise they are only counted in `tasks_without_hours`. The first
    matching area in file order wins; private areas never appear in the result.
    """
    hours: dict[str, float] = {}
    unmapped = 0.0
    goal_linked = 0.0
    without = 0

    def add(area: Area | None, amount: float) -> None:
        nonlocal unmapped, goal_linked
        if area is None:
            unmapped += amount
        elif not area.private:
            hours[area.name] = hours.get(area.name, 0.0) + amount
            if area.goal_ids:
                goal_linked += amount

    for event in events:
        amount = _event_hours(event)
        if amount is not None:
            add(_match([event.summary], (), rulebook), amount)
    for task in completed_tasks:
        area = _match([task.content], task.labels, rulebook)
        if task.duration_minutes is None:
            if area is None or not area.private:
                without += 1
        else:
            add(area, task.duration_minutes / 60)
    return AreaHours(
        hours=hours,
        unmapped_hours=unmapped,
        goal_linked_hours=goal_linked,
        tasks_without_hours=without,
    )
