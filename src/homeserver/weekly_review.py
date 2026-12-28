"""Weekly review facts: aggregates of one Monday-Sunday week compared with the week before.

The hub only assembles numbers (no LLM, no payees or names); Claude writes the narrative. The one
exception is the task graveyard, which lists the titles of the top 5 stuck tasks.
"""

import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from homeserver.agent_yield import yield_review_text
from homeserver.almanac import AlmanacError, load_almanac, review_lines
from homeserver.bridgedays import review_line, upcoming_bridge_days
from homeserver.circle import CircleRow, get_circle, review_rows, week_slots
from homeserver.company_review import review_company
from homeserver.cooling_off import saved_line
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.dark_launches import review_line as dark_launch_review_line
from homeserver.dead_series_admin import dead_series_review_rows
from homeserver.errata import review_errata_line
from homeserver.fjord import review_month_line
from homeserver.folketing import changed_between
from homeserver.folketing import review_line as folketing_review_line
from homeserver.forecast_skill import ForecastSkill, get_forecast_skill
from homeserver.gaps import incomplete_days, incomplete_note
from homeserver.horizon import longest_empty_stretch, nice_days
from homeserver.inflation import inflation_sentence
from homeserver.light import weekly_outdoor_minutes
from homeserver.line_report import line_review_line
from homeserver.lumps import review_line as lumps_review_line
from homeserver.nature import nature_line
from homeserver.normals import observed_unusual_line
from homeserver.novelty_view import novelty_line
from homeserver.papercut_clusters import CUT_WINDOW_DAYS, to_cut
from homeserver.papercut_clusters import review_line as cluster_review_line
from homeserver.presence import indoor_streak, owner_changes
from homeserver.priorities_mirror import review_mirror_line
from homeserver.pruning_admin import muted_sources
from homeserver.queries import (
    GRAVEYARD_THRESHOLD,
    get_agent_yield,
    get_completion_history,
    get_lumps,
    get_personal_inflation,
    get_ship_clock,
    get_subscriptions,
    get_task_drift,
)
from homeserver.rhythms import Rhythm, get_overdue_rhythms, rhythm_notes
from homeserver.shipped_job import load_shipped, week_key
from homeserver.slow_drives_job import get_commute_causes
from homeserver.sources.base import Record
from homeserver.sources.commute.windows import parse_windows
from homeserver.squeeze import get_squeeze
from homeserver.store.repo import Repository
from homeserver.week_margin import review_margin_line, stored_history
from homeserver.week_plans import week_plans_line
from homeserver.wish_log import load_wish_log
from homeserver.wish_log import review_line as wish_review_line
from homeserver.worth_it import MIRROR_MIN_VERDICTS, mirror_lines, parse_purchases

# WMO weather codes (Open-Meteo): drizzle, rain, showers, thunderstorm / snow, snow showers.
logger = logging.getLogger(__name__)

RAIN_CODES = frozenset({51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99})
SNOW_CODES = frozenset({71, 73, 75, 77, 85, 86})

# How far before a week to read presence changes, so the state at its start is known.
PRESENCE_LOOKBACK = timedelta(days=30)


@dataclass(frozen=True)
class Metric:
    this_week: float | None
    previous_week: float | None
    delta: float | None  # this_week - previous_week; None unless both are known


@dataclass(frozen=True)
class StuckTask:
    id: str
    content: str  # the one place a task title appears; the owner's own list, not third-party data
    postponements: int


@dataclass(frozen=True)
class WorstRate:
    key: str  # label name or project id
    tasks: int
    postponements: int
    rate: float  # postponements per task


@dataclass(frozen=True)
class Graveyard:
    """Tasks postponed 3+ times, as they stand now (not week specific)."""

    tasks: list[StuckTask]  # top 5, most postponed first
    top_label: WorstRate | None
    top_project: WorstRate | None


@dataclass(frozen=True)
class InboxItem:
    id: int
    kind: str  # "link" or "text"
    text: str | None  # shortened to INBOX_TEXT_MAX characters
    url: str | None
    age_days: int


@dataclass(frozen=True)
class WeeklyReview:
    week_start: date  # Monday
    week_end: date  # Sunday
    sections: dict[str, dict[str, Metric]]  # section -> metric name -> comparison
    sources_missing: list[str]  # sources without data in the week, or not fetched to its end
    graveyard: Graveyard | None = None  # None when no task is stuck
    forecast_line: str | None = None  # forecast report card; None until enough verified days
    overdue_rhythms: list[Rhythm] = field(default_factory=list)  # top 3, as they stand now
    quest_line: str | None = None  # side quests done this month; None without any quest
    horizon_line: str | None = None  # longest stretch without a nice item; None without calendar
    notes: list[str] = field(default_factory=list)  # days of a source left out as incomplete
    triage_line: str | None = None  # "triaged 14 tasks, 3 buried"; None without triage actions
    inbox: list[InboxItem] = field(default_factory=list)  # oldest unprocessed drop-box items
    inbox_total: int = 0  # all unprocessed items older than a day
    bridge_line: str | None = None  # best free bridge days of the next 12 months; None if none
    nature_line: str | None = None  # notable bird sighting as of the week's end; None if none
    errata_line: str | None = None  # '3 claims wrong this week: ...'; None when none were wrong
    novelty_line: str | None = None  # novelty index and stalest area; None without snapshots
    fjord_line: str | None = None  # last month's fjord high, low, temperature; first review only
    margin_line: str | None = None  # 'Last week had 21 free hours (...)'; None without history
    wish_line: str | None = None  # 'Asked but missing: ...' from the wish log; None when empty
    saved_line: str | None = None  # 'Saved by waiting: ...' from dropped wishes; None at zero
    unusual_line: str | None = None  # 'Most unusual day: ...' for the weather; None if none
    priorities_line: str | None = None  # 'Stated versus lived: ...'; first Sunday of a month only
    ship_line: str | None = (
        None  # ship clock band, e.g. 'Everything approved lands ...'; None w/o data
    )
    inflation_line: str | None = None  # 'Your prices rose X% ...'; None without data
    papercut_line: str | None = None  # '3 papercuts, 1 recurring'; None when none were logged
    slow_drive_line: str | None = None  # 'Repeat slow drives: ...'; None without repeat causes
    circle: list[CircleRow] = field(default_factory=list)  # top 3 overdue people with free slots
    yield_line: str | None = None  # 'autopilot 4.1M tokens, 3 PRs; ...'; None without agent runs
    shipped: list[str] = field(default_factory=list)  # shipped-log sentences; empty: no section
    line_line: str | None = None  # 'Line: Mon-Fri 19:00-22:00 your latency doubled ...'
    plans_line: str | None = None  # 'Plans ~1 100 kr, Eating out has 600 left'; None w/o tags
    worth_it_lines: list[str] = field(default_factory=list)  # 'Electronics: 1 of 4 worth it'
    almanac_lines: list[str] = field(default_factory=list)  # admin dates within 30 days
    company_line: str | None = None  # '2 evenings with company, your median is 3; ...'; or None
    company_nudge: str | None = None  # quiet stretch plus the Circle person longest unseen
    dead_series: list[dict[str, str]] = field(default_factory=list)  # dying series, at most 2
    third_time_line: str | None = None  # 'Tredje gang: 5 kort, ...'; None without stop answers
    lumps_line: str | None = None  # 'Næste store udgiftsmåned: ...'; None unless a month is lumpy
    dark_launch_line: str | None = None  # 'Built, not running: newly dark X'; None unless changed
    squeeze_line: str | None = None  # 'Top squeezer: swap ...; cheapest fix: ...'; None if healthy
    folketing_line: str | None = None  # 'Folketinget: 2 sager rører dine emner, ...'; None if none
    subscription_lines: list[str] = field(default_factory=list)  # price rises, unused; 1st review


def last_full_week_start(today: date) -> date:
    """The Monday of the most recent complete Monday-Sunday week before `today`."""
    return today - timedelta(days=today.weekday() + 7)


def _bounds(start: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """[Monday 00:00, next Monday 00:00) in local time as UTC; DST-safe (wall-clock midnights)."""
    first = datetime.combine(start, time.min, tzinfo=tz).astimezone(UTC)
    last = datetime.combine(start + timedelta(days=7), time.min, tzinfo=tz).astimezone(UTC)
    return first, last


def _metric(this: float | None, previous: float | None) -> Metric:
    delta = round(this - previous, 2) if this is not None and previous is not None else None
    return Metric(this, previous, delta)


def _num(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _on_good_days(records: list[Record], bad: set[date], tz: ZoneInfo) -> list[Record]:
    """Records not observed on one of the `bad` (incomplete) local days."""
    return [r for r in records if r.observed_at.astimezone(tz).date() not in bad]


def _activities(records: list[Record]) -> dict[str, float]:
    return {
        "count": float(len(records)),
        "distance_km": round(
            sum(_num(r.payload.get("distance_m")) or 0 for r in records) / 1000, 1
        ),
        "duration_h": round(sum(_num(r.payload.get("duration_s")) or 0 for r in records) / 3600, 1),
    }


def _sleep(records: list[Record], days: set[str]) -> dict[str, float | None]:
    hours = [
        secs / 3600
        for r in records
        if r.external_id in days and (secs := _num(r.payload.get("sleep_seconds"))) is not None
    ]
    return {
        "average_hours": round(sum(hours) / len(hours), 1) if hours else None,
        "nights_recorded": float(len(hours)),
    }


def _weather(records: list[Record], tz: ZoneInfo) -> dict[str, float | None]:
    """Temperature range and days with rain or snow; all None without observations."""
    if not records:
        return {
            "temperature_min_c": None,
            "temperature_max_c": None,
            "rainy_days": None,
            "snowy_days": None,
        }
    temps = [t for r in records if (t := _num(r.payload.get("temperature_c"))) is not None]
    rainy: set[date] = set()
    snowy: set[date] = set()
    for r in records:
        code = r.payload.get("weather_code")
        day = r.observed_at.astimezone(tz).date()
        if code in RAIN_CODES:
            rainy.add(day)
        elif code in SNOW_CODES:
            snowy.add(day)
    return {
        "temperature_min_c": round(min(temps), 1) if temps else None,
        "temperature_max_c": round(max(temps), 1) if temps else None,
        "rainy_days": float(len(rainy)),
        "snowy_days": float(len(snowy)),
    }


_YNAB_IGNORED_GROUPS = {"Internal Master Category", "Credit Card Payments"}


def _spending(records: list[Record], month: str) -> dict[str, float | None] | None:
    """Budget and spending of one month from the stored category records (aggregates only).

    The YNAB source keeps one record per category and month, so this is the month's state at the
    last fetch, not a per-week figure; None when the month has no records.
    """
    cats = [
        r.payload
        for r in records
        if str(r.payload.get("month", ""))[:7] == month
        and r.payload.get("group") not in _YNAB_IGNORED_GROUPS
    ]
    if not cats:
        return None
    budgeted = round(sum(_num(c.get("budgeted")) or 0 for c in cats), 2)
    spent = round(-sum(_num(c.get("activity")) or 0 for c in cats), 2)
    return {
        "month_budgeted": budgeted,
        "month_spent": spent,
        "month_spent_share": round(spent / budgeted, 3) if budgeted > 0 else None,
    }


def _event_window(
    snapshots: list[Record], start: datetime, end: datetime, tz: ZoneInfo
) -> dict[str, float] | None:
    """Count and timed hours of the events starting in [start, end); latest snapshot wins per id."""
    events: dict[str, Mapping[str, object]] = {}
    for snap in snapshots:  # oldest first
        for e in snap.payload.get("events", []):
            events[str(e["id"])] = e
    count = 0
    seconds = 0.0
    for e in events.values():
        raw = str(e["start"])
        first = datetime.fromisoformat(raw)
        if first.tzinfo is None:
            first = first.replace(tzinfo=tz)
        if not start <= first < end:
            continue
        count += 1
        if not e.get("all_day"):
            last = datetime.fromisoformat(str(e["end"]))
            if last.tzinfo is None:
                last = last.replace(tzinfo=tz)
            seconds += max((last - first).total_seconds(), 0)
    if count == 0:
        return None
    return {"events": float(count), "hours": round(seconds / 3600, 1)}


def _loan_ids(snapshot: Record) -> set[str]:
    return {str(x["id"]) for x in snapshot.payload.get("loans", [])}


def _library(
    snapshots: list[Record], first_day: date, last_day: date, start: datetime, end: datetime
) -> dict[str, float] | None:
    """Loans started (loan date in the week) and returned (gone from the last snapshot).

    `snapshots` are all library snapshots before `end`, oldest first; None without a snapshot
    taken in or before the week.
    """
    if not snapshots:
        return None
    latest = snapshots[-1]
    before = [s for s in snapshots if s.observed_at < start]
    inside = [s for s in snapshots if s.observed_at >= start]
    seen: set[str] = set()
    for s in ([before[-1]] if before else []) + inside:
        seen |= _loan_ids(s)
    started: set[str] = set()
    for s in snapshots:
        for x in s.payload.get("loans", []):
            day = x.get("loan_date")
            if day and first_day <= date.fromisoformat(day) <= last_day:
                started.add(str(x["id"]))
    return {
        "loans_started": float(len(started)),
        "loans_returned": float(len(seen - _loan_ids(latest))),
    }


def _merged_prs(
    records: list[Record], tz: ZoneInfo, bad: Collection[date] = ()
) -> dict[str, float] | None:
    """Merged PRs: the last 24h count of each local day's last fetch, summed over the week."""
    per_day: dict[date, float] = {}
    for r in records:  # oldest first, so a later run overwrites the day
        day = r.observed_at.astimezone(tz).date()
        if day not in bad:
            per_day[day] = _num(r.payload.get("merged_24h")) or 0.0
    if not per_day:
        return None
    return {"prs_merged": sum(per_day.values())}


def _mood(records: list[Record], days: set[str]) -> dict[str, float | None] | None:
    """Average mood and energy over the week's check-ins; the note text is never read."""
    picked = [r.payload for r in records if r.external_id in days]
    moods = [m for p in picked if (m := _num(p.get("mood"))) is not None]
    energies = [e for p in picked if (e := _num(p.get("energy"))) is not None]
    if not moods and not energies:
        return None
    return {
        "average_mood": round(sum(moods) / len(moods), 1) if moods else None,
        "average_energy": round(sum(energies) / len(energies), 1) if energies else None,
        "checkins": float(len(picked)),
    }


def _presence(
    repo: Repository, settings: Settings, first: datetime, last: datetime, tz: ZoneInfo
) -> dict[str, float | None] | None:
    """Days out of the house and the longest indoor streak in [first, last); None without data."""
    changes = owner_changes(repo, settings, first - PRESENCE_LOOKBACK)
    changes = [c for c in changes if c.at < last]
    if not changes:
        return None
    result = indoor_streak(changes, last - timedelta(microseconds=1), tz, 7)
    if not result.days_observed:
        return None
    return {
        "days_out": float(result.days_out or 0),
        "longest_indoor_streak_days": float(result.longest_streak_days or 0),
    }


def _stale(repo: Repository, source: str, week_end_utc: datetime) -> bool:
    """True when the source was not successfully fetched up to the end of the week."""
    status = repo.get_status(source)
    return status is None or status.last_success is None or status.last_success < week_end_utc


def _compare(
    this: Mapping[str, float | None], previous: Mapping[str, float | None]
) -> dict[str, Metric]:
    return {name: _metric(value, previous.get(name)) for name, value in this.items()}


SECTION_SOURCE = {
    "activities": "garmin",
    "sleep": "garmin",
    "tasks": "todoist",
    "weather": "weather",
    "spending": "ynab",
    "calendar": "gcal",
    "library": "library",
    "dev_activity": "github",
    "mood": "checkin",
    "presence": "network",
}

INBOX_TOP = 5
INBOX_MIN_AGE = timedelta(days=1)
INBOX_TEXT_MAX = 120

GRAVEYARD_TOP = 5
OVERDUE_RHYTHMS_TOP = 3


def _graveyard(repo: Repository, settings: Settings, clock: Clock) -> Graveyard | None:
    drift = get_task_drift(repo, settings, clock)
    if drift is None:
        return None
    stuck = [t for t in drift.tasks if t.postponements >= GRAVEYARD_THRESHOLD]
    if not stuck:
        return None
    return Graveyard(
        tasks=[StuckTask(t.id, t.content, t.postponements) for t in stuck[:GRAVEYARD_TOP]],
        top_label=WorstRate(**vars(drift.by_label[0])) if drift.by_label else None,
        top_project=WorstRate(**vars(drift.by_project[0])) if drift.by_project else None,
    )


def inbox_items(repo: Repository, now: datetime) -> tuple[list[InboxItem], int]:
    """The oldest unprocessed drop-box items older than a day (top 5) and how many there are."""
    rows = repo.list_new_captures_before(now - INBOX_MIN_AGE)
    items = [
        InboxItem(
            r.id,
            r.kind,
            r.text
            if r.text is None or len(r.text) <= INBOX_TEXT_MAX
            else r.text[:INBOX_TEXT_MAX] + "…",
            r.url,
            (now - r.created_at).days,
        )
        for r in rows[:INBOX_TOP]
    ]
    return items, len(rows)


def triage_line(repo: Repository, start: datetime, end: datetime) -> str | None:
    """ "triaged 14 tasks, 3 buried" from the week's triage_action records; None when none.

    Tasks are counted once however many actions they got; buried are those with a bury action.
    """
    actions = repo.list_records_between("todoist", "triage_action", start, end)
    if not actions:
        return None
    tasks = {str(a.payload.get("task_id")) for a in actions}
    buried = {str(a.payload.get("task_id")) for a in actions if a.payload.get("action") == "bury"}
    return f"triaged {len(tasks)} task{'' if len(tasks) == 1 else 's'}, {len(buried)} buried"


STOP_ACTIONS = ("shrink", "drop", "wait", "move_anyway")


def third_time_line(repo: Repository, start: datetime, end: datetime) -> str | None:
    """ "Tredje gang: 5 kort, 2 gjort mindre, 1 sluppet, 1 flyttet alligevel"; None when none.

    Counts the answers to the third-time stop card in the week (one triage_action each); the
    `wait` answers are in the card total only.
    """
    actions = repo.list_records_between("todoist", "triage_action", start, end)
    answers = [
        str(a.payload.get("action")) for a in actions if a.payload.get("action") in STOP_ACTIONS
    ]
    if not answers:
        return None
    return (
        f"Tredje gang: {len(answers)} kort, {answers.count('shrink')} gjort mindre, "
        f"{answers.count('drop')} sluppet, {answers.count('move_anyway')} flyttet alligevel"
    )


def quest_line(repo: Repository, week_start: date, tz: ZoneInfo) -> str | None:
    """ "Quests done this month: 3 (last stamp: Title, 25 Nov)"; None when none done or proposed.

    The month is the one the week ends in, counted up to the end of the week.
    """
    last_day = week_start + timedelta(days=6)
    month_start = datetime.combine(last_day.replace(day=1), time.min, tzinfo=tz).astimezone(UTC)
    end = _bounds(week_start, tz)[1]
    quests = repo.list_quests_between(month_start, end)
    if not quests:
        return None
    line = f"Quests done this month: {sum(1 for q in quests if q.status == 'went')}"
    last = repo.last_went_quest(end)
    if last is not None:
        day = last.starts_at.astimezone(tz)
        line += f" (last stamp: {last.title}, {day.day} {day:%b})"
    return line


def ship_line(repo: Repository, clock: Clock) -> str | None:
    """The ship clock's plain-language band; None until a week of samples exists."""
    projection = get_ship_clock(repo, clock)
    return None if projection.status == "not_enough_data" else projection.message


def yield_review_line(
    repo: Repository, settings: Settings, clock: Clock, week_end: datetime
) -> str | None:
    """What the agents cost and shipped in the review week; None when no agent ran."""
    return yield_review_text(get_agent_yield(repo, settings, clock, 7, until=week_end))


def shipped_review_lines(repo: Repository, week_start: date) -> list[str]:
    """The sentences of the review week's shipped log; empty (section omitted) when none."""
    return [i.sentence for i in load_shipped(repo, week_key(week_start)).items]


def inflation_review_line(repo: Repository, settings: Settings, clock: Clock) -> str | None:
    """The personal-inflation sentence; None until prices and spending both exist."""
    return inflation_sentence(get_personal_inflation(repo, settings, clock).inflation)


def papercut_review_line(
    repo: Repository, week_start: date, tz: ZoneInfo, now: datetime
) -> str | None:
    """ "3 papercuts, 1 recurring" for the week; None when none were logged."""
    cuts = [to_cut(p) for p in repo.papercuts_since(now - timedelta(days=CUT_WINDOW_DAYS + 7))]
    return cluster_review_line(cuts, week_start, tz)


SLOW_DRIVE_TOP = 3
SLOW_DRIVE_WEEKS = 8


def slow_drive_review_line(repo: Repository, clock: Clock) -> str | None:
    """The top 3 repeat slow-drive causes with average minutes lost; None when none repeat."""
    top = [
        c
        for c in get_commute_causes(repo, clock, SLOW_DRIVE_WEEKS)
        if c.repeat and c.kind != "none"
    ][:SLOW_DRIVE_TOP]
    if not top:
        return None
    parts = [f"{c.cause} {c.count}x, avg {round(c.avg_minutes_lost)} min" for c in top]
    return "Repeat slow drives: " + "; ".join(parts)


def squeeze_review_line(repo: Repository, settings: Settings, clock: Clock) -> str | None:
    """The top squeezer of the box and its cheapest fix; None when nothing squeezes."""
    verdict = get_squeeze(repo, settings, clock).verdict
    return f"Top squeezer: {verdict.text}" if verdict else None


def horizon_review_line(
    snapshots: list[Record], repo: Repository, settings: Settings, week_start: date
) -> str | None:
    """ "Longest stretch with nothing to look forward to: N days" for the review week; None when
    the calendar has no data (no snapshot before the end of the week)."""
    if not snapshots:
        return None
    events: dict[str, _Event] = {}
    for snap in snapshots:  # oldest first, latest snapshot wins per id
        for e in snap.payload.get("events", []):
            events[str(e["id"])] = _Event(str(e["summary"]), str(e["start"]), bool(e["all_day"]))
    last = week_start + timedelta(days=6)
    nice = nice_days(events.values(), repo.list_people(), settings, week_start, last)
    n = longest_empty_stretch(week_start, last, nice)
    return f"Longest stretch with nothing to look forward to: {_count_days(n)}"


def _count_days(n: int) -> str:
    return f"{n} day" if n == 1 else f"{n} days"


@dataclass(frozen=True)
class _Event:
    summary: str
    start: str
    all_day: bool


MODEL_NAMES = {"best_match": "best match", "dmi_seamless": "DMI", "ecmwf_ifs025": "ECMWF"}


def _unusual_line(repo: Repository, settings: Settings, obs: list[Record]) -> str | None:
    pairs = [
        (r.observed_at, t) for r in obs if (t := _num(r.payload.get("temperature_c"))) is not None
    ]
    try:
        return observed_unusual_line(repo, settings, pairs)
    except Exception:
        logger.warning("weekly review: unusual day failed", exc_info=True)
        return None


def _priorities_line(
    repo: Repository, settings: Settings, week_start: date, today: date
) -> str | None:
    try:
        return review_mirror_line(repo, settings, week_start, today)
    except Exception:
        logger.warning("weekly review: priorities mirror failed", exc_info=True)
        return None


def forecast_line(skill: ForecastSkill) -> str | None:
    """One line on which weather model was closest at home; None until there is enough data."""
    if not skill.enough_data:
        return None
    parts: list[str] = []
    for v in skill.variables:
        if not v.best:
            continue
        names = " and ".join(MODEL_NAMES.get(m, m) for m in v.best)
        days = v.best_days.get(v.best[0], 0)
        verb = "tied" if len(v.best) > 1 else "best"
        parts.append(f"{v.variable}: {names} {verb} on {days} of {skill.days} days")
    if not parts:
        return None
    return f"Forecast report card ({skill.days} verified days): " + "; ".join(parts)


def almanac_review_lines(repo: Repository, today: date) -> list[str]:
    """Admin almanac dates within 30 days that were not dismissed; empty when the file is bad."""
    try:
        entries = load_almanac()
    except (AlmanacError, OSError):
        return []
    return review_lines(entries, today, repo.list_almanac_dismissals())


def worth_it_review_lines(repo: Repository, week_start: date, today: date) -> list[str]:
    """Worth it? mirror per category: first review of a month only, and only from 5 verdicts."""
    week_end = week_start + timedelta(days=6)
    if week_end.day > 7 or week_end > today:
        return []
    verdicts = {tid: v for tid, (v, _) in repo.list_purchase_verdicts().items()}
    if len(verdicts) < MIRROR_MIN_VERDICTS:
        return []
    purchases = parse_purchases(r.payload for r in repo.list_records("ynab", "transaction"))
    return mirror_lines(verdicts, purchases)


def subscription_review_lines(
    repo: Repository, settings: Settings, clock: Clock, week_start: date, today: date
) -> list[str]:
    """Price changes and subscriptions not used in 60 days: first review of a month only."""
    week_end = week_start + timedelta(days=6)
    if week_end.day > 7 or week_end > today:
        return []
    lines: list[str] = []
    items = get_subscriptions(repo, settings, clock).items
    for i in items:
        if i.price_changed and i.previous_amount is not None:
            lines.append(f"{i.payee}: {i.previous_amount:g} -> {i.amount:g} kr {i.cadence}")
    for i in items:
        if i.unused_days is not None:
            lines.append(
                f"{i.payee}: {i.amount:g} kr {i.cadence}, not used in {i.unused_days} days"
            )
    return lines


def get_weekly_review(
    repo: Repository, settings: Settings, clock: Clock, week_start: date | None = None
) -> WeeklyReview:
    """Facts of one local Monday-Sunday week and its change against the week before.

    Defaults to the last full week. `week_start` must be a Monday that is not in the future.
    Sources with no data in the week (or not fetched to its end) are listed in `sources_missing`
    and their section is left out.
    """
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    today = now.astimezone(tz).date()
    if week_start is None:
        week_start = last_full_week_start(today)
    if week_start.weekday() != 0:
        raise ValueError("week_start must be a Monday")
    if week_start > today:
        raise ValueError("week_start must not be in the future")
    prev_start = week_start - timedelta(days=7)
    start, end = _bounds(week_start, tz)
    prev_start_utc, prev_end = _bounds(prev_start, tz)

    def between(source: str, kind: str, a: datetime, b: datetime) -> list[Record]:
        return repo.list_records_between(source, kind, a, b)

    muted_names = muted_sources(repo)
    sections: dict[str, dict[str, Metric]] = {}
    missing: list[str] = []
    notes: list[str] = []
    first_day, last_day = prev_start, week_start + timedelta(days=6)

    def left_out(source: str) -> set[date]:
        """Incomplete days of the two weeks; adds the note line when there are any."""
        bad = incomplete_days(repo, settings, clock, source, first_day, last_day)
        if (note := incomplete_note(source, len(bad))) and source not in muted_names:
            notes.append(note)
        return bad

    def week_days(first: date) -> set[str]:
        return {(first + timedelta(days=n)).isoformat() for n in range(7)}

    # Garmin: activities and sleep.
    bad_garmin = left_out("garmin")
    acts = _on_good_days(between("garmin", "activity", start, end), bad_garmin, tz)
    acts_prev = _on_good_days(
        between("garmin", "activity", prev_start_utc, prev_end), bad_garmin, tz
    )
    sleep = repo.list_records("garmin", "daily_summary")
    bad_iso = {d.isoformat() for d in bad_garmin}
    sleep_this = _sleep(sleep, week_days(week_start) - bad_iso)
    garmin_stale = _stale(repo, "garmin", end)
    if acts:
        sections["activities"] = _compare(_activities(acts), _activities(acts_prev))
    if sleep_this["nights_recorded"]:
        sections["sleep"] = _compare(sleep_this, _sleep(sleep, week_days(prev_start) - bad_iso))
    if garmin_stale or not (acts or sleep_this["nights_recorded"]):
        missing.append("garmin")

    # Todoist: completions (recorded events and snapshot differences).
    todoist_has = any(
        between("todoist", kind, start, end) for kind in ("task_completed", "task_snapshot")
    )
    if todoist_has:
        history = get_completion_history(repo, settings, clock, (today - prev_start).days + 1)
        bad_todoist = left_out("todoist")
        counts = {h.day: h.count for h in history if h.day not in bad_todoist}

        def total(first: date) -> float:
            return float(sum(counts.get(first + timedelta(days=n), 0) for n in range(7)))

        sections["tasks"] = {"completed": _metric(total(week_start), total(prev_start))}
    if not todoist_has or _stale(repo, "todoist", end):
        missing.append("todoist")

    # Weather: observations of the week.
    bad_weather = left_out("weather")
    obs = _on_good_days(between("weather", "current", start, end), bad_weather, tz)
    if obs:
        prev_obs = _on_good_days(
            between("weather", "current", prev_start_utc, prev_end), bad_weather, tz
        )
        sections["weather"] = _compare(_weather(obs, tz), _weather(prev_obs, tz))
    if not obs or _stale(repo, "weather", end):
        missing.append("weather")

    # YNAB: budget and spending of the month the week ends in.
    month, prev_month = (
        (week_start + timedelta(days=6)).isoformat()[:7],
        (prev_start + timedelta(days=6)).isoformat()[:7],
    )
    cats = repo.list_records("ynab", "category")
    spend = _spending(cats, month)
    if spend:
        sections["spending"] = _compare(spend, _spending(cats, prev_month) or {})
    if not spend or _stale(repo, "ynab", end):
        missing.append("ynab")

    # Google Calendar: events and hours from the snapshots taken up to the end of the week.
    horizon = prev_start_utc - timedelta(days=30)
    snaps = between("gcal", "event_snapshot", horizon, end)
    load = _event_window(snaps, start, end, tz)
    if load:
        sections["calendar"] = _compare(
            load, _event_window(snaps, prev_start_utc, prev_end, tz) or {}
        )
    if not load or _stale(repo, "gcal", end):
        missing.append("gcal")

    # Library: loans started and returned.
    lib = between("library", "library_snapshot", horizon, end)
    loans = _library(
        [s for s in lib if s.observed_at < end],
        week_start,
        week_start + timedelta(days=6),
        start,
        end,
    )
    if loans and any(s.observed_at >= start for s in lib):
        prev_snaps = [s for s in lib if s.observed_at < prev_end]
        sections["library"] = _compare(
            loans,
            _library(
                prev_snaps, prev_start, prev_start + timedelta(days=6), prev_start_utc, prev_end
            )
            or {},
        )
    else:
        loans = None
    if not loans or _stale(repo, "library", end):
        missing.append("library")

    # GitHub: merged PRs.
    bad_github = left_out("github")
    devs = _merged_prs(between("github", "dev_activity", start, end), tz, bad_github)
    if devs:
        prev_devs = _merged_prs(
            between("github", "dev_activity", prev_start_utc, prev_end), tz, bad_github
        )
        sections["dev_activity"] = _compare(devs, prev_devs or {})
    if not devs or _stale(repo, "github", end):
        missing.append("github")

    # Check-ins (optional): the section exists only once the week has entries.
    checkins = repo.list_records("checkin", "checkin")
    mood = _mood(checkins, week_days(week_start))
    if mood:
        sections["mood"] = _compare(mood, _mood(checkins, week_days(prev_start)) or {})

    # Presence (optional): needs the owner's devices and recorded presence changes.
    here = _presence(repo, settings, start, min(end, now), tz)
    if here:
        sections["presence"] = _compare(
            here, _presence(repo, settings, prev_start_utc, prev_end, tz) or {}
        )
    if settings.presence_device_mac_list and (not here or _stale(repo, "network", end)):
        missing.append("network")

    # Light budget (estimate): minutes outdoors in daylight, from the presence away blocks.
    outdoors = weekly_outdoor_minutes(repo, settings, week_start, now)
    if outdoors is not None:
        sections["light"] = {
            "estimated_outdoor_daylight_minutes": _metric(
                outdoors, weekly_outdoor_minutes(repo, settings, prev_start, now)
            )
        }

    # A muted source is still collected, but its sections and gap lines stay out of the review.
    missing = [m for m in missing if m not in muted_names]
    sections = {k: v for k, v in sections.items() if SECTION_SOURCE.get(k) not in muted_names}

    skill = get_forecast_skill(repo, settings, clock)
    rhythms = get_overdue_rhythms(repo, settings, clock)[:OVERDUE_RHYTHMS_TOP]
    notes += [n for n in (skill.note, *rhythm_notes(repo, settings, clock)) if n]
    inbox, inbox_total = inbox_items(repo, now)
    circle_entries = get_circle(repo, settings, clock)
    circle = (
        review_rows(circle_entries, week_slots(repo, settings, clock), today)
        if circle_entries
        else []
    )
    company = review_company(repo, settings, clock, week_start, today)
    return WeeklyReview(
        week_start,
        week_start + timedelta(days=6),
        sections,
        missing,
        _graveyard(repo, settings, clock),
        forecast_line(skill),
        rhythms,
        quest_line(repo, week_start, tz),
        horizon_review_line(snaps, repo, settings, week_start),
        notes,
        triage_line(repo, start, end),
        inbox,
        inbox_total,
        review_line(upcoming_bridge_days(repo, settings, clock)[1]),
        nature_line(repo, settings, clock, min(week_start + timedelta(days=6), today)),
        review_errata_line(repo, week_start),
        novelty_line(repo, min(week_start + timedelta(days=6), today)),
        review_month_line(repo, settings, week_start, today),
        review_margin_line(
            week_start, stored_history(repo), parse_windows(settings.commute_windows), tz
        ),
        wish_review_line(load_wish_log(repo, now)),
        saved_line(repo.cooling_saved(start, end), repo.cooling_saved()),
        _unusual_line(repo, settings, obs),
        _priorities_line(repo, settings, week_start, today),
        ship_line(repo, clock),
        inflation_review_line(repo, settings, clock),
        papercut_review_line(repo, week_start, tz, now),
        slow_drive_review_line(repo, clock),
        circle,
        yield_review_line(repo, settings, clock, end),
        shipped_review_lines(repo, week_start),
        line_review_line(repo, settings, week_start),
        week_plans_line(repo, settings, clock),
        worth_it_review_lines(repo, week_start, today),
        almanac_review_lines(repo, today),
        company.line,
        company.nudge,
        dead_series_review_rows(repo, now),
        third_time_line(repo, start, end),
        lumps_review_line(get_lumps(repo, settings, clock)),
        dark_launch_review_line(repo, week_start, today),
        squeeze_review_line(repo, settings, clock),
        folketing_review_line(changed_between(repo, start, end)),
        subscription_review_lines(repo, settings, clock, week_start, today),
    )
