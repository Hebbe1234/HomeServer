"""Rainy-day stockpile: is the coming weekend wet or cold, and which watchlist films to pre-load?

Pure functions only. The caller loads the hourly forecast, free evenings, watchlist, shelf, seen
films and free disk space, and decides whether to act on the offer (never without a tap).
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from hashlib import sha256
from zoneinfo import ZoneInfo

from homeserver.fresh_air import ForecastHour

WET_HOUR_MM = 0.2  # an hour with at least this much rain counts as wet
WET_DAY_HOURS = 4  # ... and this many wet hours make the day wet
WET_DAY_MM = 2.0  # ... or this much rain in total
COLD_DAY_MEAN_C = 2.0  # a day whose mean temperature is at or below this is cold
DEFAULT_SIZE_GB = 5.0  # assumed size when the film's size is unknown
SATURDAY, SUNDAY = 5, 6


@dataclass(frozen=True)
class IndoorScore:
    wet_days: list[date]
    cold_days: list[date]
    free_evenings: int
    indoor_days: int
    is_indoor_weekend: bool


@dataclass(frozen=True)
class WatchlistFilm:
    tmdb_id: int
    title: str
    size_gb: float | None = None
    taste: float | None = None  # higher is better; None sorts after rated films


@dataclass(frozen=True)
class Candidate:
    tmdb_id: int
    title: str
    size_gb: float


@dataclass(frozen=True)
class StockpileOffer:
    films: list[Candidate]
    total_gb: float
    score: IndoorScore
    text: str = field(default="")


def indoor_score(
    hourly_forecast: Sequence[ForecastHour], free_evenings: Collection[date], tz: str = "UTC"
) -> IndoorScore:
    zone = ZoneInfo(tz)
    by_day: dict[date, list[ForecastHour]] = {}
    for h in hourly_forecast:
        local = h.start.astimezone(zone).date()
        if local.weekday() in (SATURDAY, SUNDAY):
            by_day.setdefault(local, []).append(h)
    wet: list[date] = []
    cold: list[date] = []
    for day in sorted(by_day):
        hours = by_day[day]
        wet_hours = sum(1 for h in hours if h.precip_mm >= WET_HOUR_MM)
        if wet_hours >= WET_DAY_HOURS or sum(h.precip_mm for h in hours) >= WET_DAY_MM:
            wet.append(day)
        if sum(h.temp_c for h in hours) / len(hours) <= COLD_DAY_MEAN_C:
            cold.append(day)
    indoor = sorted(set(wet) | set(cold))
    evenings = sum(1 for d in set(free_evenings) if d in by_day)
    return IndoorScore(wet, cold, evenings, len(indoor), bool(indoor) and evenings > 0)


def weekend_order(links: Sequence[str], today: date) -> list[str]:
    """The links shuffled, the same way every day until the coming Saturday has passed.

    Each link is ranked by itself, so a film that joins or leaves does not reorder the others.
    """
    saturday = today + timedelta(days=(SATURDAY - today.weekday()) % 7)
    return sorted(links, key=lambda link: sha256(f"{saturday}|{link}".encode()).digest())


def pick_candidates(
    watchlist: Sequence[WatchlistFilm],
    shelf: Collection[int],
    seen: Collection[int],
    disk_free_gb: float | None,
    cap_films: int = 3,
    cap_gb: float = 15.0,
) -> list[Candidate]:
    budget = cap_gb if disk_free_gb is None else min(cap_gb, disk_free_gb)
    eligible = [f for f in watchlist if f.tmdb_id not in shelf and f.tmdb_id not in seen]
    # stable sort: rated films first (best taste first), then watchlist order
    ranked = sorted(eligible, key=lambda f: (f.taste is None, -(f.taste or 0.0)))
    picked: list[Candidate] = []
    used = 0.0
    for f in ranked:
        if len(picked) >= cap_films:
            break
        size = DEFAULT_SIZE_GB if f.size_gb is None else f.size_gb
        if used + size > budget:
            continue
        picked.append(Candidate(f.tmdb_id, f.title, size))
        used += size
    return picked


def build_offer(
    hourly_forecast: Sequence[ForecastHour],
    free_evenings: Collection[date],
    watchlist: Sequence[WatchlistFilm],
    shelf: Collection[int],
    seen: Collection[int],
    disk_free_gb: float | None,
    tz: str = "UTC",
    cap_films: int = 3,
    cap_gb: float = 15.0,
) -> StockpileOffer | None:
    score = indoor_score(hourly_forecast, free_evenings, tz)
    if not score.is_indoor_weekend:
        return None
    films = pick_candidates(watchlist, shelf, seen, disk_free_gb, cap_films, cap_gb)
    if not films:
        return None
    if score.wet_days:
        names = [d.strftime("%A") for d in score.wet_days]
        reason = f"Rain on {' and '.join(names)}"
    else:
        names = [d.strftime("%A") for d in score.cold_days]
        reason = f"Cold on {' and '.join(names)}"
    text = (
        f"{reason}. Add {len(films)} watchlist film{'s' if len(films) != 1 else ''} to the shelf? "
        f"({', '.join(f.title for f in films)})"
    )
    return StockpileOffer(films, sum(f.size_gb for f in films), score, text)
