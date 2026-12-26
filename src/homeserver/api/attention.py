import logging
from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.almanac import build_almanac, get_entries
from homeserver.api.arr import ArrShelf
from homeserver.api.reentry import build_reentry
from homeserver.api.weather import get_repo
from homeserver.api.welfare import _status as welfare_status
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.guest_mode import current_status
from homeserver.queries import get_arr_shelf, get_library, upcoming_birthdays
from homeserver.store.repo import Repository

log = logging.getLogger(__name__)

router = APIRouter()

Topic = Literal["home", "outdoors", "me", "upkeep"]

# Urgency rules that live in the web today (web/src/App.tsx, components/AlmanacCard.tsx);
# mirrored here so the first page can show them without loading each card.
BIRTHDAY_URGENT_DAYS = 1  # App.tsx: birthdays.some(b => b.days_until <= 1)
ALMANAC_URGENT_DAYS = 7  # AlmanacCard.tsx: ALMANAC_URGENT_DAYS

# Attention ids whose Day-screen card is private, mirroring web/src/sensitivity.ts
# (SENSITIVITY: birthday, welfare, reentry are "private"; almanac and arr-shelf are "public").
# Dropped while guest mode is on, the same flag /today reports as `guest`.
PRIVATE_ATTENTION_IDS = frozenset({"birthday", "welfare", "reentry", "storygraph-shelf"})


class AttentionItem(BaseModel):
    id: str
    text: str
    topic: Topic


class Attention(BaseModel):
    items: list[AttentionItem]


def _reentry(repo: Repository, settings: Settings, clock: Clock) -> AttentionItem | None:
    r = build_reentry(repo, settings, clock)
    if r.state == "before" and r.window is not None:
        title = r.window.title or "your trip"
        n = (
            sum(len(x) for x in (r.before.loans, r.before.birthdays, r.before.tasks))
            if r.before
            else 0
        )
        tail = f", {n} things to check first" if n else ""
        return AttentionItem(
            id="reentry",
            text=f"{title} starts {r.window.start.date().isoformat()}{tail}",
            topic="upkeep",
        )
    if r.state == "back":
        n = len(r.back.lines) if r.back else 0
        tail = f": {n} things waiting" if n else ""
        return AttentionItem(id="reentry", text=f"Welcome back{tail}", topic="upkeep")
    return None


def _welfare(request: Request, repo: Repository) -> AttentionItem | None:
    s = welfare_status(request, repo)
    if s.enabled and s.state == "nudge":
        return AttentionItem(
            id="welfare", text="Nothing from you for a while. Are you fine?", topic="me"
        )
    return None


def _birthday(repo: Repository, settings: Settings, clock: Clock) -> AttentionItem | None:
    soon = upcoming_birthdays(repo, settings, clock, BIRTHDAY_URGENT_DAYS)
    if not soon:
        return None
    first = soon[0]
    when = "today" if first.days_until == 0 else "tomorrow"
    text = f"{first.name}'s birthday is {when}"
    if len(soon) > 1:
        text += f" (and {len(soon) - 1} more)"
    return AttentionItem(id="birthday", text=text, topic="me")


def _almanac(repo: Repository, clock: Clock) -> AttentionItem | None:
    items = build_almanac(repo, get_entries(), clock, ALMANAC_URGENT_DAYS).items
    if not items:
        return None
    first = items[0]
    when = "today" if first.days_until == 0 else f"in {first.days_until} days"
    if first.days_until == 1:
        when = "tomorrow"
    return AttentionItem(id="almanac", text=f"{first.title} is due {when}", topic="upkeep")


def _round_half_up(value: float) -> int:
    """Math.round for non-negative values (Python round() rounds half to even)."""
    return int(value + 0.5)


def _arr_disk(repo: Repository, settings: Settings, clock: Clock) -> AttentionItem | None:
    result = get_arr_shelf(repo, settings, clock)
    disk = ArrShelf.from_result(result).disk if result else None
    if disk is None:
        return None
    # Same wording as arrDiskText in web/src/components/ArrShelfNote.tsx.
    left = ""
    if disk.days_left is not None:
        days = _round_half_up(disk.days_left)
        left = f", about {days} {'day' if days == 1 else 'days'} left"
    percent, limit = _round_half_up(disk.percent), _round_half_up(disk.threshold)
    text = f"Media disk {disk.path} {percent}% full (limit {limit}%){left}"
    return AttentionItem(id="arr-disk", text=text, topic="home")


def _storygraph_shelf(repo: Repository, settings: Settings, clock: Clock) -> AttentionItem | None:
    library = get_library(repo, settings, clock)
    if library is None:
        return None
    titles = [x.title for x in library.loans if x.missing_on_storygraph]
    if not titles:
        return None
    shown = ", ".join(titles[:3]) + (f" and {len(titles) - 3} more" if len(titles) > 3 else "")
    lead = "A borrowed book isn't" if len(titles) == 1 else f"{len(titles)} borrowed books aren't"
    return AttentionItem(
        id="storygraph-shelf", text=f"{lead} on StoryGraph yet: {shown}", topic="me"
    )


def build_attention(request: Request, repo: Repository) -> Attention:
    """What is urgent enough for the first page, most urgent first. Each source is independent:
    one that fails is logged and left out, the rest still answer."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    sources: tuple[tuple[str, Callable[[], AttentionItem | None]], ...] = (
        ("reentry", lambda: _reentry(repo, settings, clock)),
        ("welfare", lambda: _welfare(request, repo)),
        ("birthday", lambda: _birthday(repo, settings, clock)),
        ("almanac", lambda: _almanac(repo, clock)),
        ("arr-disk", lambda: _arr_disk(repo, settings, clock)),
        ("storygraph-shelf", lambda: _storygraph_shelf(repo, settings, clock)),
    )
    items: list[AttentionItem] = []
    for name, source in sources:
        try:
            item = source()
        except Exception:
            log.exception("attention source %s failed", name)
            continue
        if item is not None:
            items.append(item)
    try:
        guest = current_status(repo, settings, clock.now()).active
    except Exception:
        log.exception("attention guest check failed; treating as guest")
        guest = True
    if guest:
        items = [i for i in items if i.id not in PRIVATE_ATTENTION_IDS]
    return Attention(items=items)


@router.get("/attention")
def attention(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> Attention:
    """The few things that must reach the first page (re-entry, welfare, birthday, almanac, media
    disk); empty when all is calm. Private ones are left out in guest mode."""
    return build_attention(request, repo)
