"""Week of plans: the price tags of the coming week's events against the money left.

`week_of_plans` is pure: it sums `price_tag` medians of events starting in the next 7 days and
pairs the sum with the balance of the discretionary categories. Silent (None) when no event has
a tag. `week_plans_line` is the loader used by the weekly review and the week margin.
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.dossier import EventLike, _instant
from homeserver.price_tags import Spend, parse_categories, price_tag, spend_rows
from homeserver.queries import gcal_history, list_events
from homeserver.store.repo import Repository

WEEK_DAYS = 7
PLAN_ROUNDING = 10  # whole tens of kroner: the tags are medians, not exact prices


@dataclass(frozen=True)
class WeekPlans:
    planned: float  # sum of the tag medians of the coming week's events
    tagged: int  # events that contributed
    names: tuple[str, ...]  # discretionary categories with a stored balance
    left: float | None  # their summed balance; None without category records


def category_balances(
    payloads: Iterable[Mapping[str, Any]], categories: Collection[str]
) -> dict[str, float]:
    """Balance per discretionary category from the latest month that has category records."""
    wanted = {c.casefold() for c in categories}
    rows = [
        p
        for p in payloads
        if isinstance(p.get("name"), str)
        and p["name"].casefold() in wanted
        and isinstance(p.get("balance"), int | float)
    ]
    if not rows:
        return {}
    latest = max(str(p.get("month", "")) for p in rows)
    return {p["name"]: float(p["balance"]) for p in rows if str(p.get("month", "")) == latest}


def week_of_plans(
    upcoming: Sequence[EventLike],
    history: Sequence[EventLike],
    transactions: Sequence[Spend],
    categories: Collection[str],
    balances: Mapping[str, float],
    today: date,
    *,
    tz: ZoneInfo,
) -> WeekPlans | None:
    end = today + timedelta(days=WEEK_DAYS)
    planned = 0.0
    tagged = 0
    for e in upcoming:
        try:
            day = _instant(e.start, e.all_day, tz).astimezone(tz).date()
        except ValueError:
            continue
        if not today <= day < end:
            continue
        tag = price_tag(e.summary, history, transactions, categories, today, tz=tz, event_id=e.id)
        if tag is not None:
            planned += tag.median
            tagged += 1
    if tagged == 0:
        return None
    planned = round(planned / PLAN_ROUNDING) * PLAN_ROUNDING
    left = round(sum(balances.values()), 2) if balances else None
    return WeekPlans(float(planned), tagged, tuple(balances), left)


def _kr(value: float) -> str:
    return f"{round(abs(value)):,}".replace(",", " ")


def plans_line(plans: WeekPlans) -> str:
    """'Plans ~1 100 kr, Eating out has 600 left'."""
    line = f"Plans ~{_kr(plans.planned)} kr"
    if plans.left is None:
        return line
    if len(plans.names) == 1:
        subject, has, over = plans.names[0], "has", "is"
    else:
        subject, has, over = "discretionary categories", "have", "are"
    if plans.left < 0:
        return f"{line}, {subject} {over} {_kr(plans.left)} over"
    return f"{line}, {subject} {has} {_kr(plans.left)} left"


def week_plans_line(repo: Repository, settings: Settings, clock: Clock) -> str | None:
    """The line for the next 7 days, or None when no upcoming event has a price tag."""
    categories = parse_categories(settings.ynab_discretionary_categories)
    snapshot = list_events(repo, settings, clock)
    if not categories or snapshot is None:
        return None
    tz = ZoneInfo(settings.timezone)
    rows = spend_rows(r.payload for r in repo.list_records("ynab", "transaction"))
    balances = category_balances(
        (r.payload for r in repo.list_records("ynab", "category")), categories
    )
    plans = week_of_plans(
        snapshot.events,
        [*gcal_history(repo), *snapshot.events],
        rows,
        categories,
        balances,
        clock.now().astimezone(tz).date(),
        tz=tz,
    )
    return plans_line(plans) if plans else None
