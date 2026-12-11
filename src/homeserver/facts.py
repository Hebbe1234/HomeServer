"""Facts ledger: the personal assumptions the Hub is built on, and where each one lives.

Every setting that encodes something about the owner's life (home, commute, labels, thresholds)
carries `personal=True` in its field metadata (see `core.config.personal_field`) and must be
listed here; `tests/unit/test_facts.py` fails when one is missing. Facts that are hard-coded or
live in the database are listed too, so a review pass sees all of them in one place.
"""

from dataclasses import dataclass
from enum import StrEnum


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
        ("weather", "sky", "sun patch", "nature", "light", "fresh air"),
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
