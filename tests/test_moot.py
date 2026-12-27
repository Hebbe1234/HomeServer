from datetime import date

from homeserver.moot import (
    Event,
    MootContext,
    TaskInfo,
    date_passed,
    event_past,
    film_logged,
    loan_gone,
    suggest,
)

TODAY = date(2026, 12, 27)


def task(title: str, id_: str = "t1") -> TaskInfo:
    return TaskInfo(id=id_, title=title)


def test_event_past_english_and_danish() -> None:
    events = [Event("Koncert", date(2026, 12, 12))]
    s = event_past(task("Buy tickets for Koncert"), events, TODAY)
    assert s is not None and s.signal == "event_past"
    assert s.why == "event 'Koncert' ended 12 Dec"
    assert event_past(task("Køb billetter til koncert"), events, TODAY) is not None


def test_event_past_non_matches() -> None:
    events = [Event("Koncert", date(2026, 12, 12))]
    assert event_past(task("Buy milk"), events, TODAY) is None
    # extra, non-action words make the title ambiguous
    assert event_past(task("Call Koncert venue about parking"), events, TODAY) is None
    # event still ahead, or ending today
    assert event_past(task("Buy tickets for Koncert"), [Event("Koncert", TODAY)], TODAY) is None
    # a recurring event with a later occurrence
    both = [*events, Event("Koncert", date(2027, 1, 5))]
    assert event_past(task("Buy tickets for Koncert"), both, TODAY) is None


def test_loan_gone() -> None:
    s = loan_gone(task("Return library book Dune"), ["Neuromancer"])
    assert s is not None and s.signal == "loan_gone" and "Dune" in s.why
    assert loan_gone(task("Aflever bog Dune på biblioteket"), []) is not None


def test_loan_gone_non_matches() -> None:
    assert loan_gone(task("Return library book Dune"), ["Dune"]) is None
    assert loan_gone(task("Return library book"), []) is None  # no title: ambiguous
    assert loan_gone(task("Return library book Dune"), None) is None  # loans unknown
    assert loan_gone(task("Buy Dune"), []) is None


def test_film_logged() -> None:
    s = film_logged(task("Watch Parasite"), ["Parasite", "Heat"])
    assert s is not None and s.signal == "film_logged" and "Parasite" in s.why
    assert film_logged(task("Se filmen Parasite"), ["parasite"]) is not None


def test_film_logged_non_matches() -> None:
    assert film_logged(task("Watch Parasite"), ["Heat"]) is None
    assert film_logged(task("Watch"), ["Heat"]) is None
    assert film_logged(task("Buy Parasite poster"), ["Parasite"]) is None


def test_date_passed() -> None:
    s = date_passed(task("Send form by 2026-12-01"), TODAY)
    assert s is not None and s.signal == "date_passed" and "1 Dec" in s.why
    assert date_passed(task("Betal regning 12. dec"), TODAY) is not None
    assert date_passed(task("Pay bill Dec 12th"), TODAY) is not None
    assert date_passed(task("Ring til lægen 5/12"), TODAY) is not None


def test_date_passed_future_or_none() -> None:
    assert date_passed(task("Send form by 2027-01-10"), TODAY) is None
    assert date_passed(task("Ring 28/12"), TODAY) is None
    assert date_passed(task("Party 2 jan"), TODAY) is None  # yearless: means next year
    assert date_passed(task("Buy milk"), TODAY) is None
    assert date_passed(task("Plan 1 dec and 31 dec"), TODAY) is None  # one still ahead


def test_suggest_picks_best_and_skips_kept() -> None:
    ctx = MootContext(
        today=TODAY,
        events=[Event("Koncert", date(2026, 12, 12))],
        loans=[],
        diary=["Parasite"],
    )
    tasks = [task("Watch Parasite", "a"), task("Buy tickets for Koncert", "b")]
    best = suggest(tasks, ctx, set())
    assert best is not None and best.task_id == "b"  # event beats film
    again = suggest(tasks, ctx, {"b"})
    assert again is not None and again.task_id == "a"
    assert suggest(tasks, ctx, {"a", "b"}) is None
