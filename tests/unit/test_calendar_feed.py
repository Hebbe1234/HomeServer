from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.calendar_feed import (
    FeedBirthday,
    FeedGoal,
    FeedLoan,
    FeedPencil,
    FeedReservation,
    FeedTripwire,
    build_calendar,
    escape_text,
    fold_line,
)
from tests.unit.ics_parse import parse, unfold

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
TZ = ZoneInfo("Europe/Copenhagen")


def build(**kw: object) -> str:
    args: dict[str, object] = {
        "birthdays": [],
        "goals": [],
        "loans": [],
        "reservations": [],
        "include_titles": False,
        "gift_nudge_days": 7,
    }
    args.update(kw)
    return build_calendar(NOW, TZ, **args)  # type: ignore[arg-type]


def test_empty_calendar_has_header_and_names() -> None:
    cal, events = parse(build())
    assert events == []
    assert cal["VERSION"] == "2.0"
    assert cal["PRODID"] == "-//HomeServer//Hub calendar//EN"
    assert cal["X-WR-CALNAME"] == "Hub"
    assert cal["CALSCALE"] == "GREGORIAN"


def test_birthday_is_all_day_with_stable_uid_and_gift_nudge() -> None:
    b = FeedBirthday(person_id=3, name="Anna", date=date(2026, 12, 10), turning=40)
    _, events = parse(build(birthdays=[b]))
    by_uid = {e["UID"]: e for e in events}
    bday = by_uid["birthday-3-2026@homeserver"]
    assert bday["SUMMARY"] == "Anna's birthday (40)"
    assert bday["DTSTART;VALUE=DATE"] == "20261210"
    assert bday["DTEND;VALUE=DATE"] == "20261211"
    assert bday["DTSTAMP"] == "20261124T120000Z"
    assert bday["TRANSP"] == "TRANSPARENT"
    nudge = by_uid["gift-3-2026@homeserver"]
    assert nudge["SUMMARY"] == "Buy a gift for Anna"
    assert nudge["DTSTART;VALUE=DATE"] == "20261203"


def test_gift_nudge_off_or_already_past_is_skipped() -> None:
    soon = FeedBirthday(person_id=1, name="Bo", date=date(2026, 11, 28), turning=None)
    _, events = parse(build(birthdays=[soon]))
    assert [e["UID"] for e in events] == ["birthday-1-2026@homeserver"]
    assert events[0]["SUMMARY"] == "Bo's birthday"
    far = FeedBirthday(person_id=2, name="Cy", date=date(2026, 12, 30), turning=None)
    _, events = parse(build(birthdays=[far], gift_nudge_days=0))
    assert [e["UID"] for e in events] == ["birthday-2-2026@homeserver"]


def test_goal_end_is_all_day() -> None:
    _, events = parse(build(goals=[FeedGoal(id=5, name="Read 20 books", end=date(2026, 12, 31))]))
    (e,) = events
    assert e["UID"] == "goal-5@homeserver"
    assert e["SUMMARY"] == "Goal ends: Read 20 books"
    assert e["DTSTART;VALUE=DATE"] == "20261231"
    assert e["DTEND;VALUE=DATE"] == "20270101"


def test_loan_due_is_timed_with_alarm_and_hides_title_by_default() -> None:
    loan = FeedLoan(id="L9", title="Secret Book", due=date(2026, 12, 1))
    text = build(loans=[loan])
    assert "Secret Book" not in text
    _, (e,) = parse(text)
    assert e["UID"] == "loan-L9-20261201@homeserver"
    assert e["SUMMARY"] == "Library: loan due"
    assert e["DTSTART"] == "20261201T080000Z"  # 09:00 in Copenhagen (UTC+1)
    assert e["DTEND"] == "20261201T083000Z"
    assert e["ALARM-ACTION"] == "DISPLAY"
    assert e["ALARM-TRIGGER"] == "-PT15H"


def test_titles_are_included_when_asked() -> None:
    loan = FeedLoan(id="L9", title="Dune; Part, One", due=date(2026, 7, 1))
    res = FeedReservation(id="R1", title="Emma", pickup_by=date(2026, 12, 5))
    cal, events = parse(build(loans=[loan], reservations=[res], include_titles=True))
    assert cal
    summaries = {e["UID"]: e["SUMMARY"] for e in events}
    assert summaries["loan-L9-20260701@homeserver"] == "Library: loan due: Dune; Part, One"
    assert summaries["reservation-R1@homeserver"] == "Library: reservation ready: Emma"
    loan_event = next(e for e in events if e["UID"].startswith("loan-"))
    assert loan_event["DTSTART"] == "20260701T070000Z"  # UTC+2 in summer


def test_reservation_ready_is_all_day_on_pickup_by_without_title() -> None:
    res = FeedReservation(id="R1", title="Emma", pickup_by=date(2026, 12, 5))
    text = build(reservations=[res])
    assert "Emma" not in text
    _, (e,) = parse(text)
    assert e["SUMMARY"] == "Library: reservation ready"
    assert e["DTSTART;VALUE=DATE"] == "20261205"


def test_uids_are_stable_across_calls_and_output_is_deterministic() -> None:
    b = FeedBirthday(person_id=3, name="Anna", date=date(2026, 12, 10), turning=None)
    assert build(birthdays=[b]) == build(birthdays=[b])


def test_escape_text() -> None:
    assert escape_text("a,b;c\\d\ne\r\nf") == "a\\,b\\;c\\\\d\\ne\\nf"


def test_fold_line_limits_octets_and_never_splits_characters() -> None:
    line = "SUMMARY:" + "æøå" * 40
    folded = fold_line(line)
    parts = folded.split("\r\n")
    assert len(parts) > 1
    assert all(len(p.encode()) <= 75 for p in parts)
    assert all(p.startswith(" ") for p in parts[1:])
    assert "".join([parts[0], *[p[1:] for p in parts[1:]]]) == line
    assert fold_line("short") == "short"


def test_special_characters_round_trip_through_the_parser() -> None:
    name = "Æble, Ø; \\ Ål " + "x" * 90
    goal = FeedGoal(id=1, name=name, end=date(2026, 12, 31))
    text = build(goals=[goal])
    assert any(line.startswith(" ") for line in text.split("\r\n"))
    _, (e,) = parse(text)
    assert e["SUMMARY"] == "Goal ends: " + name
    assert unfold(text)


def test_event_ics_golden_text() -> None:
    from homeserver.calendar_feed import build_event_ics

    text = build_event_ics(
        NOW,
        TZ,
        uid="whatson-abc",
        summary="Dune, part 2; late",
        start=datetime(2026, 12, 11, 18, 30, tzinfo=UTC),
        end=None,
        location="Biffen, Aalborg",
        url="https://example.org/dune",
    )
    assert text == (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//HomeServer//Hub calendar//EN\r\n"
        "CALSCALE:GREGORIAN\r\nMETHOD:PUBLISH\r\nBEGIN:VEVENT\r\n"
        "UID:whatson-abc@homeserver\r\nDTSTAMP:20261124T120000Z\r\n"
        "DTSTART;TZID=Europe/Copenhagen:20261211T193000\r\n"
        "DTEND;TZID=Europe/Copenhagen:20261211T213000\r\n"
        "SUMMARY:Dune\\, part 2\\; late\r\nLOCATION:Biffen\\, Aalborg\r\n"
        "URL:https://example.org/dune\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )
    unfold(text)  # CRLF and line-length rules hold


def test_fired_tripwire_is_an_all_day_event_on_its_day() -> None:
    tw = FeedTripwire(7, "petrol cheap", date(2026, 11, 23))
    text = build(tripwires=[tw])
    assert "UID:tripwire-7-20261123@homeserver" in text
    assert "DTSTART;VALUE=DATE:20261123" in text
    assert "SUMMARY:You asked me to watch\r\n" in text
    assert "petrol cheap" not in text
    assert "SUMMARY:You asked me to watch: petrol cheap" in build(
        tripwires=[tw], include_titles=True
    )


def test_pencilled_blocks_are_tentative_transparent_with_stable_uid() -> None:
    start = datetime(2026, 11, 25, 8, 0, tzinfo=UTC)
    block = FeedPencil("t1", "Call; the bank", start, start + timedelta(minutes=30))
    first = build(pencilled=[block], include_titles=True)
    _, events = parse(first)
    (event,) = events
    assert event["UID"] == "pencil-t1@homeserver"
    assert event["STATUS"] == "TENTATIVE"
    assert event["TRANSP"] == "TRANSPARENT"
    assert event["SUMMARY"] == r"Pencilled: Call; the bank"
    assert event["DTSTART"] == "20261125T080000Z"
    assert event["DTEND"] == "20261125T083000Z"
    # a moved block keeps its UID, so calendars update instead of duplicating
    moved = FeedPencil("t1", "Call; the bank", start + timedelta(days=1), start + timedelta(days=2))
    _, again = parse(build(pencilled=[moved], include_titles=True))
    assert again[0]["UID"] == event["UID"] and again[0]["DTSTART"] != event["DTSTART"]


def test_pencilled_title_is_hidden_unless_titles_are_included() -> None:
    start = datetime(2026, 11, 25, 8, 0, tzinfo=UTC)
    block = FeedPencil("t1", "Secret", start, start + timedelta(minutes=30))
    text = build(pencilled=[block])
    assert "Secret" not in text
    assert parse(text)[1][0]["SUMMARY"] == "Pencilled"
