"""Nature radar read side: the notable line, the top species of the fortnight and the Day note.

`get_nature` loads the weekly species counts the `nature` source stores, runs the pure
`notable` rule and, for the Day screen, adds "free this evening?" from the calendar and a
clear-sky hint from the stored hourly cloud cover. Data older than 14 days is treated as absent.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import list_events
from homeserver.sources.nature.notable import (
    RECENT_DAYS,
    SEASON_GAP_WEEKS,
    BaselineWeek,
    Sighting,
    notable,
)
from homeserver.store.repo import Repository

STALE_DAYS = 14
TOP_SPECIES = 5
EVENING_START = time(17, 0)
EVENING_END = time(22, 0)

Status = Literal["ok", "stale", "unknown"]


@dataclass(frozen=True)
class TopSpecies:
    species: str
    count: int
    nearest_km: float
    name_da: str | None = None  # the Danish name, when GBIF has one


@dataclass(frozen=True)
class NatureResult:
    status: Status  # unknown: nothing stored yet; stale: last fetch older than 14 days
    as_of: datetime | None  # when the source last fetched successfully
    notable: str | None
    top_species: list[TopSpecies]
    note: str | None  # the single Day-screen line; None when nothing is notable


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _load(repo: Repository, today: date) -> tuple[list[Sighting], list[BaselineWeek]]:
    since = datetime.combine(
        _monday(today - timedelta(days=RECENT_DAYS)) - timedelta(weeks=SEASON_GAP_WEEKS),
        time(0),
        tzinfo=UTC,
    )
    sightings: list[Sighting] = []
    for r in repo.list_records("nature", "species_week", since=since):
        p = r.payload
        week = r.observed_at.astimezone(UTC).date()
        if week > today:
            continue
        name = p.get("name_da")
        sightings.append(
            Sighting(
                str(p["species"]),
                week,
                int(p["count"]),
                float(p["nearest_km"]),
                name if isinstance(name, str) and name else None,
            )
        )
    baseline = [
        BaselineWeek(
            str(r.payload["species"]),
            int(r.payload["year"]),
            int(r.payload["week"]),
            int(r.payload["count"]),
        )
        for r in repo.list_records("nature", "species_week_baseline")
    ]
    return sightings, baseline


def _top(sightings: list[Sighting], today: date) -> list[TopSpecies]:
    recent_start = _monday(today - timedelta(days=RECENT_DAYS))
    counts: dict[str, int] = {}
    nearest: dict[str, float] = {}
    for s in sightings:
        if s.week >= recent_start:
            counts[s.species] = counts.get(s.species, 0) + s.count
            nearest[s.species] = min(nearest.get(s.species, s.nearest_km), s.nearest_km)
    names = {s.species: s.name for s in sightings if s.name}
    ranked = sorted(counts, key=lambda sp: (-counts[sp], sp))[:TOP_SPECIES]
    return [TopSpecies(sp, counts[sp], round(nearest[sp], 2), names.get(sp)) for sp in ranked]


def _fresh(repo: Repository, now: datetime) -> tuple[Status, datetime | None]:
    status = repo.get_status("nature")
    if status is None or status.last_success is None:
        return "unknown", None
    if now - status.last_success > timedelta(days=STALE_DAYS):
        return "stale", status.last_success
    return "ok", status.last_success


def nature_line(repo: Repository, settings: Settings, clock: Clock, as_of: date) -> str | None:
    """The notable line as it stood on `as_of` (the weekly review passes the review week's
    Sunday); None when the source is stale or has nothing to say."""
    state, _ = _fresh(repo, clock.now())
    if state != "ok":
        return None
    sightings, baseline = _load(repo, as_of)
    return notable(sightings, baseline, as_of)


def _evening_free(repo: Repository, settings: Settings, clock: Clock, tz: ZoneInfo) -> bool | None:
    snapshot = list_events(repo, settings, clock)
    if snapshot is None:
        return None
    day = clock.now().astimezone(tz).date()
    start = datetime.combine(day, EVENING_START, tzinfo=tz)
    end = datetime.combine(day, EVENING_END, tzinfo=tz)
    for e in snapshot.events:
        if e.all_day:
            continue
        a, b = datetime.fromisoformat(e.start), datetime.fromisoformat(e.end)
        a = a if a.tzinfo else a.replace(tzinfo=tz)
        b = b if b.tzinfo else b.replace(tzinfo=tz)
        if a < end and b > start:
            return False
    return True


def _clear_evening(repo: Repository, settings: Settings, clock: Clock, tz: ZoneInfo) -> bool:
    weather = repo.latest_record("weather", "current")
    if weather is None:
        return False
    day = clock.now().astimezone(tz).date()
    pcts: list[float] = []
    for row in weather.payload.get("cloud_hours", []):
        try:
            t = datetime.fromisoformat(row["time"])
            pct = float(row["pct"])
        except (KeyError, TypeError, ValueError):
            continue
        t = (t if t.tzinfo else t.replace(tzinfo=UTC)).astimezone(tz)
        if t.date() == day and EVENING_START <= t.time() < EVENING_END:
            pcts.append(pct)
    return bool(pcts) and sum(pcts) / len(pcts) < settings.sky_cloud_max_pct


def get_nature(repo: Repository, settings: Settings, clock: Clock) -> NatureResult:
    now = clock.now()
    tz = ZoneInfo(settings.timezone)
    state, as_of = _fresh(repo, now)
    if state != "ok":
        return NatureResult(state, as_of, None, [], None)
    today = now.astimezone(UTC).date()
    sightings, baseline = _load(repo, today)
    line = notable(sightings, baseline, today)
    note = None
    if line is not None:
        hints = []
        if _evening_free(repo, settings, clock, tz):
            hints.append("you are free this evening")
        if _clear_evening(repo, settings, clock, tz):
            hints.append("clear sky expected")
        note = ", ".join([line, *hints])
    return NatureResult("ok", as_of, line, _top(sightings, today), note)
