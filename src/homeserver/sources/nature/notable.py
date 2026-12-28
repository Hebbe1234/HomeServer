"""The pure "is anything worth a line today" rule for the nature radar.

Input is what the hub already stores: this year's species-per-week sightings and the baseline
of the same ISO weeks in earlier years. Output is at most one short line, so the Day note stays
quiet; the same input always gives the same line.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

RECENT_DAYS = 14  # "last two weeks": GBIF lags by about ten days
SEASON_GAP_WEEKS = 8  # first of the season = not logged in the 8 weeks before the recent window
RARE_MAX_BASELINE = 2  # at most this many logged in the matching weeks of all earlier years
RARE_MAX_KM = 5.0
UNUSUAL_MIN_COUNT = 20
UNUSUAL_FACTOR = 3.0
BASELINE_YEARS = 3


@dataclass(frozen=True)
class Sighting:
    species: str
    week: date  # the Monday of the ISO week
    count: int
    nearest_km: float
    name: str | None = None  # Danish name for the line; the Latin species when absent


@dataclass(frozen=True)
class BaselineWeek:
    species: str
    year: int
    week: int  # ISO week number
    count: int


@dataclass(frozen=True)
class _Candidate:
    rank: int  # kind priority: lower wins
    distance: float
    species: str
    line: str


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def notable(
    sightings: list[Sighting],
    baseline: list[BaselineWeek],
    today: date,
    baseline_years: int = BASELINE_YEARS,
) -> str | None:
    recent_start = _monday(today - timedelta(days=RECENT_DAYS))
    season_start = recent_start - timedelta(weeks=SEASON_GAP_WEEKS)

    recent: dict[str, list[Sighting]] = defaultdict(list)
    earlier_this_season: set[str] = set()
    for sighting in sightings:
        if sighting.week >= recent_start:
            recent[sighting.species].append(sighting)
        elif sighting.week >= season_start:
            earlier_this_season.add(sighting.species)

    candidates: list[_Candidate] = []
    for species, weeks in recent.items():
        label = next((w.name for w in weeks if w.name), species)
        iso_weeks = {w.week.isocalendar().week for w in weeks}
        history = sum(b.count for b in baseline if b.species == species and b.week in iso_weeks)
        total = sum(w.count for w in weeks)
        nearest = min(w.nearest_km for w in weeks)
        if nearest <= RARE_MAX_KM and history <= RARE_MAX_BASELINE:
            candidates.append(
                _Candidate(
                    0,
                    nearest,
                    species,
                    f"Rare nearby: {label}, {total} logged {nearest:.0f} km away",
                )
            )
        elif species not in earlier_this_season and history > 0:
            candidates.append(
                _Candidate(
                    1,
                    nearest,
                    species,
                    f"First {label} of the season: {total} logged, nearest {nearest:.0f} km away",
                )
            )
        mean = history / baseline_years
        if total >= UNUSUAL_MIN_COUNT and total >= UNUSUAL_FACTOR * mean:
            candidates.append(
                _Candidate(
                    2,
                    -float(total),
                    species,
                    f"Unusually many {label}: {total} logged (about {mean:.0f} in a normal year)",
                )
            )
    if not candidates:
        return None
    return min(candidates, key=lambda c: (c.rank, c.distance, c.species)).line
