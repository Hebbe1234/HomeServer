"""Facts ledger: the personal assumptions the Hub is built on, and where each one lives.

Every setting that encodes something about the owner's life (home, commute, labels, thresholds)
carries `personal=True` in its field metadata (see `core.config.personal_field`) and must be
listed here; `tests/unit/test_facts.py` fails when one is missing. Facts that are hard-coded or
live in the database are listed too, so a review pass sees all of them in one place.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Any

from homeserver.core.config import Settings
from homeserver.timeline import POOR_SLEEP_SECONDS


class Where(StrEnum):
    ENV = "env"
    DB = "db"
    CODE = "code"


@dataclass(frozen=True)
class Fact:
    key: str
    label: str
    where: Where
    dependents: tuple[str, ...]
    review_interval_days: int
    settings: tuple[str, ...] = ()  # Settings field names (where == ENV)
    where_detail: str = ""  # table or module for DB / code facts
    issue: int | None = None  # tracking issue for hard-coded facts


FACTS: tuple[Fact, ...] = (
    Fact(
        "home_location",
        "Home coordinates",
        Where.ENV,
        ("weather", "sky", "nature", "light", "fresh air"),
        365,
        settings=("home_lat", "home_lon"),
    ),
    Fact(
        "timezone",
        "Timezone",
        Where.ENV,
        ("day boundaries", "brief", "triage", "spoken brief"),
        365,
        settings=("timezone",),
    ),
    Fact(
        "work_days_hours",
        "Work days and hours",
        Where.CODE,
        ("commute windows", "day kinds", "week margin", "bridge days"),
        180,
        where_detail="homeserver.daykind (Mon-Fri workdays), sources.commute.windows",
        issue=1196,
    ),
    Fact(
        "commute_route",
        "Commute origin and destination",
        Where.ENV,
        ("commute", "slow drives", "brief"),
        180,
        settings=("commute_home", "commute_work"),
    ),
    Fact(
        "commute_windows",
        "Commute measurement windows",
        Where.ENV,
        ("commute", "commute causes"),
        180,
        settings=("commute_windows",),
    ),
    Fact(
        "bin_schedule",
        "Bin collection schedule",
        Where.DB,
        ("rhythms", "today", "brief"),
        180,
        where_detail="calendar events / Todoist recurring tasks",
    ),
    Fact(
        "sleep_window",
        "Sleep window and poor-sleep threshold",
        Where.CODE,
        ("sleep", "night shift", "welfare", "timeline"),
        180,
        where_detail="homeserver.timeline.POOR_SLEEP_SECONDS",
        issue=1196,
    ),
    Fact(
        "todoist_hidden_label",
        "Todoist label that hides a task",
        Where.ENV,
        ("tasks", "task graveyard", "what next"),
        365,
        settings=("todoist_hidden_label",),
    ),
    Fact(
        "price_thresholds",
        "Spending and price thresholds",
        Where.ENV,
        ("worth it", "cooling off", "budget", "electricity meter"),
        180,
        settings=(
            "worthit_min_amount",
            "worthit_categories",
            "ynab_discretionary_categories",
            "meter_extra_dkk_per_kwh",
        ),
    ),
    Fact(
        "electricity_area",
        "Electricity price area",
        Where.ENV,
        ("electricity prices", "meter", "runway"),
        365,
        settings=("electricity_area",),
    ),
    Fact(
        "birthday_people",
        "Birthday and circle person list",
        Where.DB,
        ("birthdays", "circle", "gift ideas", "brief"),
        180,
        where_detail="birthday and circle tables",
    ),
    Fact(
        "day_off_holidays",
        "Days off and public holidays (Danish)",
        Where.CODE,
        ("day kinds", "bridge days", "week margin"),
        365,
        where_detail="homeserver.daykind (Nager.Date DK, Easter fallback)",
    ),
    Fact(
        "owner_identity",
        "Owner accounts and trusted networks",
        Where.ENV,
        ("auth", "remote access"),
        180,
        settings=("owner_emails", "owner_sub", "trusted_networks", "presence_device_macs"),
    ),
    Fact(
        "personal_services",
        "Personal service accounts and subscriptions",
        Where.ENV,
        ("whats on", "streaming", "library", "reading list", "film night"),
        180,
        settings=(
            "library_branches",
            "streaming_my_services",
            "letterboxd_user",
            "simkl_client_id",
            "storygraph_username",
            "fuel_station_id",
            "fjord_stations",
            "cast_devices",
        ),
    ),
    Fact(
        "away_and_horizon_keywords",
        "Keywords that mark trips, guests and open horizons",
        Where.ENV,
        ("away", "horizon", "reentry", "guests"),
        365,
        settings=("away_keywords", "horizon_keywords", "guest_keywords"),
    ),
)

FACTS_BY_KEY: dict[str, Fact] = {f.key: f for f in FACTS}


def covered_settings() -> set[str]:
    """Settings field names that some fact accounts for."""
    return {name for fact in FACTS for name in fact.settings}


_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_MAX_PEOPLE_SHOWN = 8


def _setting_line(settings: Settings, name: str) -> str:
    """One `name: value` line for a setting. Opaque ids and device addresses are never echoed."""
    value = getattr(settings, name)
    empty = value is None or value == ""
    if name == "owner_sub":
        return f"{name}: " + ("not set" if empty else "set")
    if name == "presence_device_macs":
        count = 0 if empty else len([m for m in str(value).split(",") if m.strip()])
        return f"{name}: " + (f"{count} set" if count else "not set")
    return f"{name}: " + ("not set" if empty else str(value))


def _birthday_line(people: list[tuple[str, int, int]], today: date) -> str:
    if not people:
        return "No people yet"

    def next_occurrence(month: int, day: int) -> date:
        for year in (today.year, today.year + 1, today.year + 4):  # 29 Feb needs a leap year
            try:
                d = date(year, month, day)
            except ValueError:
                continue
            if d >= today:
                return d
        return date.max

    ordered = sorted(people, key=lambda p: next_occurrence(p[1], p[2]))
    shown = [f"{name} ({day} {_MONTHS[month - 1]})" for name, month, day in ordered]
    more = len(shown) - _MAX_PEOPLE_SHOWN
    text = ", ".join(shown[:_MAX_PEOPLE_SHOWN]) + (f", +{more} more" if more > 0 else "")
    return f"{len(people)} people: {text}"


def fact_values(
    settings: Settings, people: list[tuple[str, int, int]], today: date
) -> dict[str, list[str]]:
    """What the hub currently believes for every fact, as short readable lines.

    `people` is (name, birth month, birth day) for the birthday list. Facts whose value lives
    in an external calendar or task list have no lines; the UI then points at `where_detail`.
    """
    hours = POOR_SLEEP_SECONDS // 3600
    code: dict[str, list[str]] = {
        "work_days_hours": ["Workdays: Mon-Fri, minus public holidays"],
        "sleep_window": [f"Poor sleep: under {hours} h"],
        "day_off_holidays": ["Danish public holidays (Nager.Date, Easter fallback)"],
        "birthday_people": [_birthday_line(people, today)],
        "bin_schedule": [],
    }
    out: dict[str, list[str]] = {}
    for fact in FACTS:
        if fact.where == Where.ENV:
            out[fact.key] = [_setting_line(settings, n) for n in fact.settings]
        else:
            out[fact.key] = code.get(fact.key, [])
    return out


def facts_status(
    confirmations: dict[str, datetime],
    now: datetime,
    values: dict[str, list[str]] | None = None,
) -> list[dict[str, Any]]:
    """Every registry fact with its last confirmation, due date and `due` flag.

    A fact never confirmed is due (its `due_at` is null). Due facts come first, never-confirmed
    ones before the rest, then the most overdue; the others follow by soonest due date.
    """
    rows: list[tuple[tuple[int, datetime, str], dict[str, Any]]] = []
    for fact in FACTS:
        last = confirmations.get(fact.key)
        due_at = None if last is None else last + timedelta(days=fact.review_interval_days)
        due = due_at is None or due_at <= now
        item: dict[str, Any] = {
            "key": fact.key,
            "label": fact.label,
            "where": fact.where.value,
            "where_detail": fact.where_detail,
            "settings": list(fact.settings),
            "issue": fact.issue,
            "dependents": list(fact.dependents),
            "review_interval_days": fact.review_interval_days,
            "last_confirmed_at": None if last is None else last.isoformat(),
            "due_at": None if due_at is None else due_at.isoformat(),
            "due": due,
            "values": (values or {}).get(fact.key, []),
        }
        order = (0 if due else 1, due_at or datetime.min.replace(tzinfo=now.tzinfo), fact.key)
        rows.append((order, item))
    rows.sort(key=lambda r: r[0])
    return [item for _, item in rows]
