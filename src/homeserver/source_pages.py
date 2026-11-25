"""Registry of source badges shown on the Day screen (one entry per source page)."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.repo import Repository

CountFn = Callable[[Repository, Settings, Clock], int | None]
Entry = Literal["badge", "card"]


@dataclass(frozen=True)
class Badge:
    id: str  # matches the source name in the SourceRegistry
    label: str
    count_fn: CountFn | None
    entry: Entry


class BadgeRegistry:
    def __init__(self) -> None:
        self._badges: list[Badge] = []

    def register_badge(
        self, id: str, label: str, count_fn: CountFn | None = None, entry: Entry = "badge"
    ) -> None:
        if any(b.id == id for b in self._badges):
            raise ValueError(f"badge already registered: {id}")
        self._badges.append(Badge(id, label, count_fn, entry))

    def all(self) -> list[Badge]:
        return list(self._badges)


default_badges = BadgeRegistry()
register_badge = default_badges.register_badge

register_badge("github", "Dev")
