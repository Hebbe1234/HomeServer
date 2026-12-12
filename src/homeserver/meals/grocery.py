"""The week's grocery list from the dinner plan, and pushing it to Todoist once per item.

`grocery_list` is pure. Ingredients merge when name (case-insensitive) and unit (case-insensitive)
match; quantities are summed and multiplied by `servings_factor` (planned servings divided by the
recipe's servings, 1 by default) and rounded to two decimals. Free-text meals contribute nothing.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

import httpx

from homeserver.core.config import Settings
from homeserver.meals.repo import MealsRepo, PlanEntry, Recipe
from homeserver.sources.base import Record
from homeserver.sources.todoist.client import TIMEOUT_SECONDS, create_task
from homeserver.store.repo import Repository

PUSH_SOURCE = "meals"
PUSH_KIND = "grocery_push"
_WEEK = re.compile(r"^(\d{4})-W(\d{2})$")


class GroceryNotConfigured(Exception):
    """No Todoist token is set, so nothing can be pushed."""


@dataclass(frozen=True)
class GroceryItem:
    name: str
    qty: float
    unit: str = ""


def grocery_list(
    plan_entries: Sequence[PlanEntry],
    recipes: Sequence[Recipe],
    servings_factor: float = 1.0,
) -> list[GroceryItem]:
    by_id = {r.id: r for r in recipes}
    names: dict[tuple[str, str], tuple[str, str]] = {}
    totals: dict[tuple[str, str], float] = {}
    for entry in plan_entries:
        recipe = by_id.get(entry.recipe_id) if entry.recipe_id is not None else None
        if recipe is None:
            continue
        for ing in recipe.ingredients:
            key = (ing.name.strip().casefold(), ing.unit.strip().casefold())
            names.setdefault(key, (ing.name.strip(), ing.unit.strip()))
            totals[key] = totals.get(key, 0.0) + ing.qty * servings_factor
    items = [GroceryItem(names[k][0], round(q, 2), names[k][1]) for k, q in totals.items()]
    return sorted(items, key=lambda i: (i.name.casefold(), i.unit.casefold()))


def item_text(item: GroceryItem) -> str:
    """The Todoist task text, "milk 2 l"; no quantity when it is zero."""
    parts = [item.name]
    if item.qty:
        parts.append(f"{item.qty:g}")
        if item.unit:
            parts.append(item.unit)
    return " ".join(parts)


def iso_week(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def week_range(week: str) -> tuple[date, date]:
    """Monday and Sunday of an ISO week like "2026-W51"; ValueError when it is not one."""
    m = _WEEK.match(week)
    if m is None:
        raise ValueError(f"not an ISO week (expected like 2026-W51): {week}")
    year, number = int(m.group(1)), int(m.group(2))
    monday = date.fromisocalendar(year, number, 1)  # raises ValueError for week 00 / 54
    return monday, date.fromisocalendar(year, number, 7)


def current_week(settings: Settings, now: datetime) -> str:
    return iso_week(now.astimezone(ZoneInfo(settings.timezone)).date())


def week_items(repo: Repository, week: str, servings_factor: float = 1.0) -> list[GroceryItem]:
    start, end = week_range(week)
    meals = MealsRepo(repo.session)
    return grocery_list(meals.get_plan(start, end), meals.list_recipes(), servings_factor)


@dataclass(frozen=True)
class PushResult:
    week: str
    created: int
    skipped: int
    items: list[str]


async def push_grocery(
    repo: Repository,
    settings: Settings,
    now: datetime,
    week: str,
    servings_factor: float = 1.0,
) -> PushResult:
    """Create one Todoist task per merged item not yet pushed for `week`.

    Each created item is recorded and committed at once, so a Todoist failure half way leaves the
    already pushed items recorded and a retry creates only the rest. Raises GroceryNotConfigured
    without a token and TodoistWriteError when Todoist refuses.
    """
    if settings.todoist_token is None:
        raise GroceryNotConfigured
    items = [item_text(i) for i in week_items(repo, week, servings_factor)]
    prefix = f"{week}|"
    done = {
        r.external_id
        for r in repo.list_records(PUSH_SOURCE, PUSH_KIND)
        if r.external_id.startswith(prefix)
    }
    created = 0
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
        for text in items:
            if prefix + text in done:
                continue
            await create_task(
                client,
                settings.todoist_token.get_secret_value(),
                text,
                project_id=settings.grocery_project_id,
            )
            repo.upsert_record(Record(PUSH_SOURCE, PUSH_KIND, prefix + text, {"week": week}, now))
            repo.session.commit()
            created += 1
    return PushResult(week, created, len(items) - created, items)
