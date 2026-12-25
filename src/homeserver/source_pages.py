"""Registry of source badges shown on the Day screen (one entry per source page)."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import (
    get_goal_progress,
    get_reading_list,
    list_network_devices,
    network_summary,
)
from homeserver.store.repo import Repository

CountFn = Callable[[Repository, Settings, Clock], int | None]
AttentionFn = Callable[[Repository, Settings, Clock], bool]
Entry = Literal["badge", "card"]


@dataclass(frozen=True)
class Badge:
    id: str  # matches the source name in the SourceRegistry
    label: str
    count_fn: CountFn | None
    entry: Entry
    sourceless: bool = False  # not backed by a fetching source, so always enabled
    attention_fn: AttentionFn | None = None  # true: the pill shows an accent dot


class BadgeRegistry:
    def __init__(self) -> None:
        self._badges: list[Badge] = []

    def register_badge(
        self,
        id: str,
        label: str,
        count_fn: CountFn | None = None,
        entry: Entry = "badge",
        sourceless: bool = False,
        attention_fn: AttentionFn | None = None,
    ) -> None:
        if any(b.id == id for b in self._badges):
            raise ValueError(f"badge already registered: {id}")
        self._badges.append(Badge(id, label, count_fn, entry, sourceless, attention_fn))

    def all(self) -> list[Badge]:
        return list(self._badges)


default_badges = BadgeRegistry()
register_badge = default_badges.register_badge


def _goals_behind(repo: Repository, settings: Settings, clock: Clock) -> int:
    return sum(1 for g in get_goal_progress(repo, settings, clock) if g.status == "behind")


def _unread(repo: Repository, settings: Settings, clock: Clock) -> int:
    return get_reading_list(repo, settings, clock).unread_total


def _network_online(repo: Repository, settings: Settings, clock: Clock) -> int:
    return network_summary(list_network_devices(repo), clock.now()).online


def _unknown_online(repo: Repository, settings: Settings, clock: Clock) -> bool:
    return network_summary(list_network_devices(repo), clock.now()).unknown_online > 0


register_badge("github", "Dev")
register_badge("instapaper", "Instapaper", _unread)
register_badge("ynab", "YNAB")
register_badge("weather", "Weather")
register_badge("whats_on", "What's on")
register_badge("letterboxd", "Films")
register_badge("storygraph", "Books")
register_badge("goals", "Goals", _goals_behind, sourceless=True)
register_badge("network", "Network", _network_online, attention_fn=_unknown_online)
