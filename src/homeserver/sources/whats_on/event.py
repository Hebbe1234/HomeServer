import hashlib
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx

EVENT_KINDS = (
    "film",
    "theatre",
    "concert",
    "exhibition",
    "festival",
    "market",
    "sport",
    "library",
    "other",
)


@dataclass(frozen=True)
class Event:
    """The one common event record every adapter maps to. `start`/`end` are timezone-aware."""

    kind: str
    title: str
    venue: str
    start: datetime
    url: str | None = None  # ticket or info page
    end: datetime | None = None
    provider: str = ""  # the adapter that delivered it
    own_link: bool = True  # True when `url` is the venue's own page (preferred when deduping)
    language: str | None = None  # language / subtitles
    three_d: bool | None = None
    price: float | None = None  # DKK, lowest ticket price
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind not in EVENT_KINDS:
            raise ValueError(f"unknown event kind: {self.kind}")
        if self.start.tzinfo is None or (self.end is not None and self.end.tzinfo is None):
            raise ValueError("Event times must be timezone-aware")


class EventAdapter(Protocol):
    """One adapter per provider. Adding or dropping one touches nothing else but the wiring."""

    name: str

    async def fetch(self, client: httpx.AsyncClient) -> list[Event]: ...


_FOLD = str.maketrans({"ø": "o", "æ": "ae", "ß": "ss", "đ": "d", "ł": "l"})


def _norm(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.casefold().translate(_FOLD))
    stripped = "".join(c for c in folded if not unicodedata.combining(c))
    return " ".join("".join(c if c.isalnum() else " " for c in stripped).split())


def dedupe_key(event: Event) -> str:
    """Stable id from title, venue and start (to the minute, in UTC)."""
    start = event.start.astimezone(UTC).strftime("%Y%m%d%H%M")
    raw = f"{_norm(event.title)}|{_norm(event.venue)}|{start}"
    return hashlib.sha1(raw.encode(), usedforsecurity=False).hexdigest()[:24]


def dedupe(events: list[Event]) -> list[Event]:
    """One event per title, venue and start. The venue's own link wins, then the first seen."""
    chosen: dict[str, Event] = {}
    for event in events:
        key = dedupe_key(event)
        current = chosen.get(key)
        if current is None or (event.own_link and not current.own_link):
            chosen[key] = event
    return list(chosen.values())
