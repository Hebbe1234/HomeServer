"""Personal inflation: the official sub-indices weighted by the owner's own budget shares.

Pure functions over plain numbers. Weights come from trailing-12-month category spend
(aggregates only); indices are chained month to month, never averaged raw across years.
"""

from dataclasses import dataclass
from typing import Literal

MONTHS = 12
State = Literal["ok", "no_mapping", "no_data"]


@dataclass(frozen=True)
class CategoryInput:
    name: str  # YNAB category group
    spend: float  # trailing 12 months, positive
    allowance_then: float | None  # monthly allowance 12 months ago, None without history
    allowance_now: float | None


@dataclass(frozen=True)
class CategoryInflation:
    name: str
    weight: float  # share of the trailing 12 months of spending, sums to 1
    price_change_pct: float  # this category's own 12-month price change
    contribution_pct: float  # points of the personal change, sums to personal_pct
    allowance_change_pct: float | None
    behind_allowance: bool | None  # allowance rose less than prices; None without history


@dataclass(frozen=True)
class PersonalInflation:
    state: State
    period: str | None  # last month of the chain, YYYY-MM
    personal_pct: float | None
    headline_pct: float | None
    categories: list[CategoryInflation]  # largest contribution first
    largest_contributor: str | None
    missing: list[str]  # groups with spend but no usable index chain
    summary: str


def month_back(period: str, n: int) -> str:
    total = int(period[:4]) * 12 + int(period[5:7]) - 1 - n
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def series_growth(series: dict[str, float], end: str, months: int = MONTHS) -> float | None:
    """Growth over `months` months ending at `end`, chained from the monthly links."""
    growth = 1.0
    for k in range(months, 0, -1):
        prev, cur = series.get(month_back(end, k)), series.get(month_back(end, k - 1))
        if not prev or cur is None or prev <= 0:
            return None
        growth *= cur / prev
    return growth - 1


def _links(series: dict[str, float], end: str) -> list[float] | None:
    out: list[float] = []
    for k in range(MONTHS, 0, -1):
        prev, cur = series.get(month_back(end, k)), series.get(month_back(end, k - 1))
        if not prev or cur is None or prev <= 0:
            return None
        out.append(cur / prev)
    return out


def _pct(x: float) -> float:
    return round(x * 100, 1) + 0.0


def _empty(state: State, summary: str, missing: list[str] | None = None) -> PersonalInflation:
    return PersonalInflation(state, None, None, None, [], None, missing or [], summary)


def personal_inflation(
    categories: list[CategoryInput],
    series: dict[str, dict[str, float]],
    headline: dict[str, float] | None,
    end: str | None,
) -> PersonalInflation:
    """Personal vs headline 12-month change for the chain ending at month `end`.

    Each month the personal index moves by the weighted mean of the categories' monthly
    links; the 12 links are multiplied. A category's contribution is its share of each
    month's move, scaled by the personal index at the start of that month, so the
    contributions add up to the personal change.
    """
    if end is None:
        return _empty("no_data", "No price index data yet.")
    usable: list[tuple[CategoryInput, list[float]]] = []
    missing: list[str] = []
    for cat in categories:
        if cat.spend <= 0:
            continue
        links = _links(series.get(cat.name, {}), end)
        if links is None:
            missing.append(cat.name)
        else:
            usable.append((cat, links))
    total = sum(c.spend for c, _ in usable)
    if not usable or total <= 0:
        return _empty("no_data", "No category has both spending and a price index yet.", missing)

    weights = [c.spend / total for c, _ in usable]
    level = 1.0
    contrib = [0.0] * len(usable)
    for m in range(MONTHS):
        moves = [w * (links[m] - 1) for w, (_, links) in zip(weights, usable, strict=True)]
        for i, move in enumerate(moves):
            contrib[i] += level * move
        level *= 1 + sum(moves)
    personal = level - 1

    out: list[CategoryInflation] = []
    for w, cn, (cat, links) in zip(weights, contrib, usable, strict=True):
        price = 1.0
        for link in links:
            price *= link
        price -= 1
        change: float | None = None
        if cat.allowance_then and cat.allowance_then > 0 and cat.allowance_now is not None:
            change = cat.allowance_now / cat.allowance_then - 1
        out.append(
            CategoryInflation(
                name=cat.name,
                weight=round(w, 3),
                price_change_pct=_pct(price),
                contribution_pct=_pct(cn),
                allowance_change_pct=None if change is None else _pct(change),
                behind_allowance=None if change is None else change < price,
            )
        )
    out.sort(key=lambda c: -c.contribution_pct)
    head = series_growth(headline, end) if headline else None
    top = out[0]
    summary = f"Your prices rose {_pct(personal)}% over 12 months"
    if head is not None:
        summary += f"; the headline says {_pct(head)}%"
    summary += f". {top.name} {top.price_change_pct:+.1f}% is the biggest contributor."
    return PersonalInflation(
        state="ok",
        period=end,
        personal_pct=_pct(personal),
        headline_pct=None if head is None else _pct(head),
        categories=out,
        largest_contributor=top.name,
        missing=missing,
        summary=summary,
    )


def inflation_sentence(result: PersonalInflation) -> str | None:
    """One plain sentence for the weekly review and the Budget screen; None without data."""
    if result.state != "ok" or result.personal_pct is None or not result.categories:
        return None
    top = result.categories[0]
    line = f"Your prices rose {result.personal_pct}% over 12 months"
    if result.headline_pct is not None:
        line += f"; the headline says {result.headline_pct}%"
    line += f". {top.name} {top.price_change_pct:+.1f}% is why."
    behind = [c.name for c in result.categories if c.behind_allowance]
    if behind:
        line += f" Behind your allowance: {', '.join(behind)}."
    return line
