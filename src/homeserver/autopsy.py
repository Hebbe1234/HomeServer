"""Idea autopsy: did a shipped epic earn its place? (#1550)

Pure, no I/O: a loader/validator for `docs/feature-keys.yaml` and a verdict rule over 30-day use
counts. Only counts and feature names go in; the verdict text is one plain line.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any

import yaml

WINDOW_DAYS = 30
CARD_MIN_VIEWS = 20
CARD_MIN_ACTIONS = 3
TOOL_MIN_CALLS = 3
KINDS = frozenset({"card", "mcp_tool"})


@dataclass(frozen=True)
class FeatureKey:
    kind: str
    name: str


@dataclass(frozen=True)
class EpicKeys:
    epic: int
    title: str
    closed: date
    keys: tuple[FeatureKey, ...]


@dataclass(frozen=True)
class Verdict:
    label: str  # keep | unused | too_early
    reason: str


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def load_feature_keys(text: str) -> list[EpicKeys]:
    """Parse and validate the feature-keys yaml; raise ValueError on any problem."""
    data: Any = yaml.safe_load(text)
    if not isinstance(data, dict) or not isinstance(data.get("epics"), list):
        raise ValueError("feature keys: top level must have an 'epics' list")
    out: list[EpicKeys] = []
    seen: set[int] = set()
    for raw in data["epics"]:
        if not isinstance(raw, dict):
            raise ValueError("feature keys: each epic must be a mapping")
        try:
            epic, title, closed, raw_keys = raw["epic"], raw["title"], raw["closed"], raw["keys"]
        except KeyError as exc:
            raise ValueError(f"feature keys: epic entry missing {exc}") from exc
        if not isinstance(epic, int) or not isinstance(title, str) or not isinstance(closed, date):
            raise ValueError(f"feature keys: bad epic/title/closed in {raw!r}")
        if epic in seen:
            raise ValueError(f"feature keys: duplicate epic {epic}")
        seen.add(epic)
        if not isinstance(raw_keys, list) or not raw_keys:
            raise ValueError(f"feature keys: epic {epic} needs at least one key")
        keys = []
        for k in raw_keys:
            if not isinstance(k, dict) or k.get("kind") not in KINDS:
                raise ValueError(f"feature keys: epic {epic} has an unknown kind in {k!r}")
            if not isinstance(k.get("name"), str) or not k["name"]:
                raise ValueError(f"feature keys: epic {epic} has a key without a name")
            keys.append(FeatureKey(kind=k["kind"], name=k["name"]))
        out.append(EpicKeys(epic=epic, title=title, closed=closed, keys=tuple(keys)))
    return out


def verdict(kind: str, uses_30d: int, views_30d: int, days_of_data: int = WINDOW_DAYS) -> Verdict:
    """keep / unused / too_early for one card (views + actions) or MCP tool (calls)."""
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}")
    if kind == "card":
        shown = f"opened {_plural(views_30d, 'time', 'times')} in {WINDOW_DAYS} days"
        keep = views_30d >= CARD_MIN_VIEWS and uses_30d >= CARD_MIN_ACTIONS
    else:
        shown = f"called {_plural(uses_30d, 'time', 'times')} in {WINDOW_DAYS} days"
        keep = uses_30d >= TOOL_MIN_CALLS
    if days_of_data < WINDOW_DAYS:
        return Verdict("too_early", f"only {days_of_data} days of data, {shown}")
    label = "keep" if keep else "unused"
    return Verdict(label, f"{shown}, {label}")
