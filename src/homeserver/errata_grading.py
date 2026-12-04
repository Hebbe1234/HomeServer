"""Errata grading: pure graders per claim kind, the observation loaders and the nightly job.

A grader is a pure function (claim, observed) -> Grade. `observed` is whatever the loader for
the claim's kind pulled from stored records; when it is missing or too thin the grade is
`ungradable`, never `miss`.
"""

import asyncio
import logging
import statistics
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import select

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.db import OpenRepo
from homeserver.store.models import ClaimRow
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

Outcome = Literal["hit", "miss", "ungradable"]
RUN_SOURCE = "errata_grading"

COMMUTE_TOLERANCE_MIN = 5.0
COMMUTE_TOLERANCE_PCT = 0.2
CLOUD_TOLERANCE_PCT = 25.0


@dataclass(frozen=True)
class Claim:
    kind: str
    subject_date: date
    value: dict[str, Any]


@dataclass(frozen=True)
class Grade:
    outcome: Outcome
    detail: str


Observed = dict[str, Any]
Grader = Callable[[Claim, Observed], Grade]
Loader = Callable[[Repository, Claim, ZoneInfo], Observed]


def _ungradable(why: str) -> Grade:
    return Grade("ungradable", why)


def grade_commute(claim: Claim, observed: Observed) -> Grade:
    """Claimed minutes vs the median drive that day, within 5 min or 20 %, whichever is more."""
    seconds: list[float] = observed.get("travel_seconds") or []
    claimed = claim.value.get("minutes")
    if not seconds or not isinstance(claimed, int | float):
        return _ungradable("no drive times observed")
    actual = statistics.median(seconds) / 60
    tolerance = max(COMMUTE_TOLERANCE_MIN, COMMUTE_TOLERANCE_PCT * float(claimed))
    detail = f"claimed {claimed:g} min, actual {actual:.0f} min"
    return Grade("hit" if abs(actual - claimed) <= tolerance else "miss", detail)


def grade_cloud_cover(claim: Claim, observed: Observed) -> Grade:
    """Claimed cloud cover vs the mean observed over the window, within 25 points."""
    pcts: list[float] = observed.get("cloud_pct") or []
    claimed = claim.value.get("cloud_pct")
    if not pcts or not isinstance(claimed, int | float):
        return _ungradable("no cloud cover observed")
    actual = sum(pcts) / len(pcts)
    detail = f"claimed {claimed:g} % cloud, actual {actual:.0f} %"
    return Grade("hit" if abs(actual - claimed) <= CLOUD_TOLERANCE_PCT else "miss", detail)


def grade_price_hourly(claim: Claim, observed: Observed) -> Grade:
    """The claimed window was cheap if its realised average is at most the day's average."""
    window: list[float] = observed.get("window_prices") or []
    day: list[float] = observed.get("day_prices") or []
    expected = observed.get("window_hours")
    if not window or not day or len(window) != expected:
        return _ungradable("realised prices missing for the window")
    actual = sum(window) / len(window)
    mean = sum(day) / len(day)
    detail = f"window {actual:.2f} vs day {mean:.2f} DKK/kWh"
    return Grade("hit" if actual <= mean else "miss", detail)


GRADERS: dict[str, Grader] = {
    "home_to_work": grade_commute,
    "cloud_cover": grade_cloud_cover,
    "price_hourly": grade_price_hourly,
}


def _local_day_bounds(day: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    start = datetime.combine(day, datetime.min.time(), tzinfo=tz)
    return start, datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=tz)


def _window(claim: Claim) -> tuple[datetime, datetime] | None:
    try:
        start = datetime.fromisoformat(str(claim.value["window_start"]))
        end = datetime.fromisoformat(str(claim.value["window_end"]))
    except (KeyError, ValueError):
        return None
    return (start, end) if start.tzinfo and end.tzinfo and end > start else None


def load_commute(repo: Repository, claim: Claim, tz: ZoneInfo) -> Observed:
    start, end = _local_day_bounds(claim.subject_date, tz)
    direction = claim.value.get("direction")
    records = repo.list_records_between("commute", "drive_time", start, end)
    return {
        "travel_seconds": [
            float(r.payload["travel_seconds"])
            for r in records
            if r.payload.get("direction") == direction
            and isinstance(r.payload.get("travel_seconds"), int | float)
        ]
    }


def load_cloud_cover(repo: Repository, claim: Claim, tz: ZoneInfo) -> Observed:
    """Per hour of the window, the cloud value from the weather snapshot taken nearest to it."""
    window = _window(claim)
    if window is None:
        return {}
    start, end = window
    lo = start.replace(minute=0, second=0, microsecond=0)
    # Hour start (UTC) -> (distance of the snapshot from the hour, pct).
    best: dict[datetime, tuple[float, float]] = {}
    horizon = timedelta(hours=6)
    for r in repo.list_records_between("weather", "current", lo - horizon, end + horizon):
        for entry in r.payload.get("cloud_hours") or []:
            try:
                at = datetime.fromisoformat(str(entry["time"]))
                pct = float(entry["pct"])
            except (KeyError, TypeError, ValueError):
                continue
            if at.tzinfo is None:
                at = at.replace(tzinfo=tz)
            if not lo <= at < end:
                continue
            distance = abs((r.observed_at - at).total_seconds())
            if at not in best or distance < best[at][0]:
                best[at] = (distance, pct)
    return {"cloud_pct": [pct for _, pct in best.values()]}


def load_prices(repo: Repository, claim: Claim, tz: ZoneInfo) -> Observed:
    window = _window(claim)
    if window is None:
        return {}
    day_start, day_end = _local_day_bounds(claim.subject_date, tz)
    records = repo.list_records_between("electricity", "spot_price", day_start, day_end)
    prices = [
        (r.observed_at, float(r.payload["dkk_per_kwh"]))
        for r in records
        if isinstance(r.payload.get("dkk_per_kwh"), int | float)
    ]
    start, end = window
    hours = int((end - start).total_seconds() // 3600)
    return {
        "window_hours": hours,
        "window_prices": [p for at, p in prices if start <= at < end],
        "day_prices": [p for _, p in prices],
    }


LOADERS: dict[str, Loader] = {
    "home_to_work": load_commute,
    "cloud_cover": load_cloud_cover,
    "price_hourly": load_prices,
}


def grade_claim(repo: Repository, claim: Claim, grader_key: str, tz: ZoneInfo) -> Grade:
    grader = GRADERS.get(grader_key)
    loader = LOADERS.get(grader_key)
    if grader is None or loader is None:
        return _ungradable(f"no grader {grader_key}")
    return grader(claim, loader(repo, claim, tz))


def grade_due_claims(repo: Repository, settings: Settings, clock: Clock) -> int:
    """Grade every ungraded claim whose subject date has passed; returns how many. No commit."""
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    today = now.astimezone(tz).date()
    rows = repo.session.scalars(
        select(ClaimRow)
        .where(ClaimRow.graded_at.is_(None), ClaimRow.subject_date < today)
        .order_by(ClaimRow.id)
    ).all()
    for row in rows:
        try:
            grade = grade_claim(
                repo, Claim(row.kind, row.subject_date, row.value), row.grader_key, tz
            )
        except Exception:
            logger.warning("errata: grading claim %s failed", row.id, exc_info=True)
            continue
        row.outcome = grade.outcome
        row.detail = grade.detail
        row.graded_at = now
    repo.session.flush()
    return sum(1 for r in rows if r.graded_at is not None)


def make_grading_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    def run_once() -> None:
        started = clock.now()
        with open_repo() as repo:
            try:
                graded = grade_due_claims(repo, settings, clock)
                repo.session.commit()
            except Exception as exc:
                repo.session.rollback()
                repo.add_run(RUN_SOURCE, started, False, 0, str(exc)[:500])
                repo.session.commit()
                raise
            repo.add_run(RUN_SOURCE, started, True, graded, None)
            repo.session.commit()

    async def job() -> None:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("errata grading failed")

    return job
