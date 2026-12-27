"""Fresh start state: today's offer (stored once per landmark) and the restart / drop actions.

`current_offer` loads goals, rhythms, birthdays and day kinds, leaves out items that were
dropped, and asks `fresh_start.pick_offer` for the offer. The offer is stored when it first
shows (landmark day or the day after), so one offer a week holds and a dropped item never
returns. Restarting a goal archives it and starts a new window at the smaller target;
restarting a rhythm resets its clock (see `rhythms.get_overdue_rhythms`).
"""

from dataclasses import dataclass
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.daykind import kinds_between, known_holidays
from homeserver.fresh_start import HORIZON_DAYS, GoalActivity, pick_offer
from homeserver.queries import get_goal_progress
from homeserver.rhythms import Rhythm, get_overdue_rhythms
from homeserver.store.repo import FreshStartOffer, Repository

OPEN = "offered"


class OfferNotFound(Exception):
    pass


class OfferClosed(Exception):
    pass


@dataclass(frozen=True)
class OfferView:
    id: int | None  # None when the offer is not stored (read-only callers)
    kind: str
    name: str
    days: int
    restart_target: float
    landmark_kind: str
    landmark_date: date
    landmark_label: str
    message: str


def _message(kind: str, name: str, target: float, label: str) -> str:
    if kind == "goal":
        return f"{label}. Restart '{name}' with a target of {target:g}?"
    return f"{label}. Restart '{name}' and count from here?"


def _view(o: FreshStartOffer) -> OfferView:
    return OfferView(
        o.id,
        o.item_kind,
        o.item_name,
        o.days,
        o.restart_target,
        o.landmark_kind,
        o.landmark_date,
        o.landmark_label,
        _message(o.item_kind, o.item_name, o.restart_target, o.landmark_label),
    )


def _goal_activities(
    repo: Repository, settings: Settings, clock: Clock, skip: set[str]
) -> tuple[list[GoalActivity], dict[str, str]]:
    """Active goals with their last progress date, and a name -> goal id map."""
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    out: list[GoalActivity] = []
    ids: dict[str, str] = {}
    for g in get_goal_progress(repo, settings, clock):
        if str(g.id) in skip or g.stale:
            continue
        if g.metric == "manual":
            dates = [e.entry_date for e in repo.list_goal_entries(g.id) if e.amount > 0]
            last = max(dates) if dates else None
        else:  # sourced goals have no entry dates: any progress counts as active today
            last = today if g.progress > 0 else None
        out.append(GoalActivity(g.name, g.target, g.progress, g.period_start, g.period_end, last))
        ids[g.name] = str(g.id)
    return out, ids


def current_offer(
    repo: Repository, settings: Settings, clock: Clock, *, store: bool = True
) -> OfferView | None:
    """Today's offer, or None. With `store` the offer is recorded the first time it shows."""
    now = clock.now()
    today = now.astimezone(ZoneInfo(settings.timezone)).date()
    offers = repo.list_fresh_start_offers()
    dropped = {(o.item_kind, o.item_id) for o in offers if o.status == "dropped"}
    last_offered = max((o.landmark_date for o in offers), default=None)
    goals, goal_ids = _goal_activities(
        repo, settings, clock, {i for k, i in dropped if k == "goal"}
    )
    rhythms = [
        r for r in get_overdue_rhythms(repo, settings, clock) if ("rhythm", r.key) not in dropped
    ]
    people = [(p.name, date(2000, p.birth_month, p.birth_day)) for p in repo.list_people()]
    first = today - timedelta(days=10)
    last = today + timedelta(days=HORIZON_DAYS)
    kinds = kinds_between(first, last, known_holidays(repo.session, first, last))
    offer = pick_offer(goals, rhythms, today, people, kinds, settings, last_offered)
    if offer is None or not offer.visible:
        return None
    # One offer a week: once an offer for this landmark was acted on, nothing else is offered.
    same = [o for o in offers if o.landmark_date == offer.landmark.day]
    if any(o.status != OPEN for o in same):
        return None
    open_here = next((o for o in same if o.status == OPEN), None)
    if open_here is not None:
        return _view(open_here)
    item = offer.item
    item_id = goal_ids[item.name] if item.kind == "goal" else _rhythm_key(rhythms, item.name)
    m = offer.landmark
    if not store:
        return OfferView(
            None,
            item.kind,
            item.name,
            item.days,
            item.restart_target,
            m.kind,
            m.day,
            m.label,
            _message(item.kind, item.name, item.restart_target, m.label),
        )
    row = repo.add_fresh_start_offer(
        item.kind, item_id, item.name, item.days, item.restart_target, m.kind, m.day, m.label, now
    )
    return _view(row)


def _rhythm_key(rhythms: list[Rhythm], title: str) -> str:
    return next(r.key for r in rhythms if r.title == title)


def _open_offer(repo: Repository, offer_id: int) -> FreshStartOffer:
    offer = repo.get_fresh_start_offer(offer_id)
    if offer is None:
        raise OfferNotFound(f"no fresh-start offer {offer_id}")
    if offer.status != OPEN:
        raise OfferClosed(f"offer {offer_id} is already {offer.status}")
    return offer


def restart_offer(repo: Repository, settings: Settings, clock: Clock, offer_id: int) -> None:
    """Restart the offered item: a goal gets a new window at the smaller target, a rhythm a
    fresh clock."""
    offer = _open_offer(repo, offer_id)
    now = clock.now()
    if offer.item_kind == "goal":
        old = repo.get_goal(int(offer.item_id))
        if old is None or old.archived:
            raise OfferClosed("the goal is gone")
        today = now.astimezone(ZoneInfo(settings.timezone)).date()
        length = max((old.period_end - old.period_start).days, 1)
        repo.archive_goal(old.id)
        repo.add_goal(
            old.name,
            old.metric,
            offer.restart_target,
            old.unit,
            today,
            today + timedelta(days=length),
            now,
        )
    repo.resolve_fresh_start_offer(offer_id, "restarted", now)


def drop_offer(repo: Repository, clock: Clock, offer_id: int) -> None:
    """Let the item go for good: it is never offered again."""
    _open_offer(repo, offer_id)
    repo.resolve_fresh_start_offer(offer_id, "dropped", clock.now())
