"""Shipped log: turn the week's merged PRs into a few plain sentences (pure, no I/O).

Chore, test, CI, dependency, docs and refactor work is skipped, so is anything labelled `chore`
or opened by dependabot. PRs are grouped by the title prefix before the first colon; each group
becomes one sentence built from the latest PR's cleaned title, with "(+N more)" for the rest.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from homeserver.sources.github.client import ShippedPr

WINDOW_DAYS = 7
MAX_ITEMS = 8

SKIP_PREFIXES = frozenset({"chore", "test", "tests", "ci", "deps", "docs", "refactor", "bump"})
SKIP_LABELS = frozenset({"chore"})

# Area (lower case title prefix) -> hash route of the page where it lives. Best effort.
AREA_PAGES: dict[str, str] = {
    "day screen": "#/",
    "day": "#/",
    "edition": "#/edition",
    "the edition": "#/edition",
    "away": "#/away",
    "admin page": "#/admin",
    "admin": "#/admin",
    "access": "#/access",
    "exposure ledger": "#/access",
    "backlog": "#/backlog",
    "triage": "#/triage",
    "inbox": "#/inbox",
    "ark": "#/s/ark",
    "circle": "#/s/circle",
    "meter": "#/s/meter",
    "weather": "#/s/weather",
    "electricity": "#/s/electricity",
    "fuel": "#/s/fuel",
}

_PR_REF = re.compile(r"\s*\(#\d+\)\s*$")
_PREFIX = re.compile(r"^([^:]{1,40}):\s+(\S.*)$")


@dataclass(frozen=True)
class ShippedItem:
    area: str
    sentence: str
    link: str | None
    plain: str | None = None  # the sentence explained in everyday words, when written


def _clean(text: str) -> str:
    text = _PR_REF.sub("", text).strip()
    return text[:1].upper() + text[1:]


def _split(title: str) -> tuple[str | None, str]:
    """(prefix, rest) for 'Prefix: rest'; (None, cleaned title) when there is no prefix."""
    m = _PREFIX.match(title.strip())
    if m is None:
        return None, _clean(title)
    return m.group(1).strip(), _PR_REF.sub("", m.group(2)).strip()


def _skipped(pr: ShippedPr) -> bool:
    title = pr.title.strip().lower()
    head = re.split(r"[:(\s]", title, maxsplit=1)[0]
    return (
        head in SKIP_PREFIXES
        or bool(SKIP_LABELS & {label.lower() for label in pr.labels})
        or "dependabot" in pr.author.lower()
    )


def build_shipped(prs: list[ShippedPr], now: datetime) -> list[ShippedItem]:
    """Up to MAX_ITEMS items for PRs merged in the 7 days before `now`, newest group first."""
    since = now - timedelta(days=WINDOW_DAYS)
    groups: dict[str, list[tuple[ShippedPr, str]]] = {}
    labels: dict[str, str] = {}
    for pr in sorted(prs, key=lambda p: (p.merged_at, p.number), reverse=True):
        if pr.merged_at < since or pr.merged_at > now or _skipped(pr):
            continue
        prefix, rest = _split(pr.title)
        area = prefix if prefix is not None else rest
        key = area.lower()
        labels.setdefault(key, area[:1].upper() + area[1:])
        groups.setdefault(key, []).append((pr, rest))
    items: list[ShippedItem] = []
    for key, members in groups.items():  # insertion order = newest PR first
        rest = members[0][1]
        area = labels[key]
        more = len(members) - 1
        sentence = rest if area == rest else f"{area}: {rest}"
        if more:
            sentence += f" (+{more} more)"
        items.append(ShippedItem(area=area, sentence=sentence, link=AREA_PAGES.get(key)))
    return items[:MAX_ITEMS]
