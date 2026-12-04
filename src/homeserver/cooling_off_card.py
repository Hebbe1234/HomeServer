"""The decision card for a due cooling-off item: what it means in the owner's own numbers.

Only YNAB aggregates (category balance, total left to spend) and the search index are used; no
payees or transactions exist here. Missing data omits lines and sets `available: false`.
Kept apart from `cooling_off` because the repository imports that module and this one needs the
queries (which import the repository).
"""

from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from homeserver.cooling_off import format_kr
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import BudgetSummary, get_budget_summary
from homeserver.search.query import search
from homeserver.store.repo import CoolingItem, Repository

# Search source -> label shown on the card. Only birthdays' `gift:` refs count (not people).
DUPLICATE_SOURCES = {
    "library": "library",
    "letterboxd": "films",
    "storygraph": "books",
    "birthdays": "gift ideas",
}
PER_SOURCE_LIMIT = 5

SearchFn = Callable[[str, str], list[dict[str, str]]]  # (source, query) -> [{ref, title}]


def _find_category(budget: BudgetSummary, wanted: str) -> tuple[str, float] | None:
    want = wanted.strip().casefold()
    if not want:
        return None
    cats = [c for g in budget.groups for c in g.categories]
    for match in (lambda n: n == want, lambda n: want in n):
        for c in cats:
            if match(c.name.casefold()):
                return c.name, c.remaining
    return None


def budget_part(budget: BudgetSummary, category: str, price: int) -> dict[str, Any]:
    has_data = bool(budget.groups)
    out: dict[str, Any] = {"available": has_data, "stale": budget.stale if has_data else None}
    found = _find_category(budget, category) if has_data else None
    if found is None:
        out["category"] = {"available": False}
    else:
        name, balance = found
        after = balance - price
        out["category"] = {
            "available": True,
            "name": name,
            "balance": balance,
            "after_price": after,
            "over_by": max(0.0, -after),
        }
    if has_data:
        left = round(sum(g.remaining for g in budget.groups), 2)
        out["left_to_spend"] = {
            "available": True,
            "now": left,
            "after_price": round(left - price, 2),
        }
    else:
        out["left_to_spend"] = {"available": False}
    return out


def lines_for(price: int, budget: dict[str, Any], duplicates: list[dict[str, str]]) -> list[str]:
    lines: list[str] = []
    cat = budget["category"]
    if cat["available"]:
        text = f"{cat['name']}: {format_kr(cat['balance'])} left"
        if cat["over_by"] > 0:
            text += f", over by {format_kr(cat['over_by'])}"
        else:
            text += f", {format_kr(cat['after_price'])} after paying {format_kr(price)}"
        lines.append(text)
    left = budget["left_to_spend"]
    if left["available"]:
        now, after = format_kr(left["now"]), format_kr(left["after_price"])
        lines.append(f"Left to spend: {now}, {after} after paying")
    for d in duplicates:
        lines.append(f"Already in your {d['source']}: {d['title']}")
    return lines


def find_duplicates(name: str, search_fn: SearchFn) -> list[dict[str, str]]:
    hits: list[dict[str, str]] = []
    for source, label in DUPLICATE_SOURCES.items():
        for r in search_fn(source, name):
            if source == "birthdays" and not r["ref"].startswith("gift:"):
                continue
            hits.append({"source": label, "title": r["title"], "ref": r["ref"]})
    return hits


def build_card(
    price: int, budget: BudgetSummary, category: str, duplicates: list[dict[str, str]]
) -> dict[str, Any]:
    part = budget_part(budget, category, price)
    return {"budget": part, "duplicates": duplicates, "lines": lines_for(price, part, duplicates)}


def _index_search(session: Session) -> SearchFn:
    def run(source: str, q: str) -> list[dict[str, str]]:
        found = search(session, q, source, PER_SOURCE_LIMIT)
        return [
            {"ref": r["ref"], "title": r["title"]} for g in found["groups"] for r in g["results"]
        ]

    return run


def decision_card(
    repo: Repository, settings: Settings, clock: Clock, item: CoolingItem
) -> dict[str, Any]:
    budget = get_budget_summary(repo, settings, clock)
    duplicates = find_duplicates(item.name, _index_search(repo.session))
    return build_card(item.price_dkk, budget, settings.cooling_off_category, duplicates)
