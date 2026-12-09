from datetime import date, datetime
from zoneinfo import ZoneInfo

from homeserver.horizon import HorizonPick
from homeserver.library_events import library_event_line, match_library_events
from homeserver.queries import LoanResult, ReservationResult, WhatsOnEvent

TZ = ZoneInfo("Europe/Copenhagen")
NOW = datetime(2026, 12, 7, 9, 0, tzinfo=TZ)  # Monday


def ev(title: str, venue: str, day: int, hour: int = 17, kind: str = "library") -> WhatsOnEvent:
    return WhatsOnEvent(
        kind=kind,
        title=title,
        venue=venue,
        start=datetime(2026, 12, day, hour, 0, tzinfo=TZ),
        end=None,
        url=None,
        provider="aalborgbibliotekerne",
        language=None,
        three_d=None,
        price=None,
        free=True,
        seen=False,
    )


def reservation(branch: str | None, state: str = "ready") -> ReservationResult:
    return ReservationResult("r", "Book", state, date(2026, 12, 12), pickup_branch=branch)


def loan(due: date) -> LoanResult:
    return LoanResult("l", "Loaned", due, False)


def match(events, reservations=(), loans=(), reading=(), free=()):  # type: ignore[no-untyped-def]
    return match_library_events(events, reservations, loans, reading, set(free), NOW)


def test_no_rule_applies_gives_nothing() -> None:
    assert match([ev("Talk", "Hovedbiblioteket", 10)]) is None
    assert library_event_line(None, NOW.date()) is None


def test_ready_reservation_at_the_same_branch_matches() -> None:
    m = match([ev("Concert", "Hovedbiblioteket", 10)], [reservation("Aalborg Hovedbibliotek")])
    assert m is not None and m.reasons == ["reservation"]


def test_reservation_elsewhere_or_waiting_does_not_match() -> None:
    e = [ev("Concert", "Hovedbiblioteket", 10)]
    assert match(e, [reservation("Hasseris Bibliotek")]) is None
    assert match(e, [reservation("Hovedbiblioteket", state="waiting")]) is None


def test_loan_due_this_week_matches_until_the_due_date() -> None:
    e = [ev("Concert", "Hasseris Bibliotek", 10)]
    m = match(e, loans=[loan(date(2026, 12, 12))])
    assert m is not None and m.reasons == ["loan"]
    assert match(e, loans=[loan(date(2026, 12, 9))]) is None  # event after the due date
    assert match(e, loans=[loan(date(2026, 12, 20))]) is None  # not this week


def test_reading_topic_in_title_matches() -> None:
    m = match([ev("Forfatteraften med Hanne Vibeke Holst", "X", 10)], reading=["holst"])
    assert m is not None and m.reasons == ["topic"]
    assert match([ev("Talk", "X", 10)], reading=["holst", "ab"]) is None


def test_free_evening_matches_only_for_evening_events() -> None:
    assert match([ev("Talk", "X", 10)], free=[date(2026, 12, 10)]) is not None
    assert match([ev("Talk", "X", 10, hour=10)], free=[date(2026, 12, 10)]) is None


def test_branch_plus_free_evening_beats_topic_only() -> None:
    topic = ev("Holst aften", "Hasseris Bibliotek", 8)
    branch = ev("Concert", "Hovedbiblioteket", 10)
    m = match(
        [topic, branch],
        [reservation("Hovedbiblioteket")],
        reading=["holst"],
        free=[date(2026, 12, 10)],
    )
    assert m is not None and m.event is branch
    assert m.reasons == ["reservation", "free_evening"]


def test_ties_go_to_the_earlier_event_and_input_order_is_irrelevant() -> None:
    a, b = ev("A talk", "X", 9), ev("B talk", "X", 10)
    free = [date(2026, 12, 9), date(2026, 12, 10)]
    assert match([b, a], free=free).event is a  # type: ignore[union-attr]
    assert match([a, b], free=free).event is a  # type: ignore[union-attr]


def test_past_and_non_library_events_are_ignored() -> None:
    past = ev("Old", "Hovedbiblioteket", 7, hour=8)
    film = ev("Film", "Hovedbiblioteket", 10, kind="film")
    assert match([past, film], [reservation("Hovedbiblioteket")]) is None


def test_line_names_day_time_place_and_reason() -> None:
    m = match([ev("Concert", "Hovedbiblioteket", 10)], [reservation("Hovedbiblioteket")])
    assert m is not None
    assert library_event_line(m, NOW.date()) == (
        "Thursday 17:00 free event Concert at Hovedbiblioteket, your reservation is ready there."
    )


def test_horizon_pick_from_match() -> None:
    m = match([ev("Concert", "Hovedbiblioteket", 10)], [reservation("Hovedbiblioteket")])
    assert m is not None
    assert m.pick() == HorizonPick("Concert at Hovedbiblioteket", date(2026, 12, 10))


def test_match_shows_up_as_a_horizon_item() -> None:
    from homeserver.core.config import Settings
    from homeserver.horizon import build_horizon

    m = match([ev("Concert", "Hovedbiblioteket", 10)], [reservation("Hovedbiblioteket")])
    assert m is not None
    settings = Settings(database_url="postgresql://x/y", home_lat=1.0, home_lon=2.0)
    h = build_horizon([], [], [m.pick()], settings, NOW.date())
    assert h.next is not None
    assert (h.next.title, h.next.days_until, h.next.source) == (
        "Concert at Hovedbiblioteket",
        3,
        "pick",
    )
