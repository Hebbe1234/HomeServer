from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.dossier import ForecastHour, build_dossier, normalise_title
from homeserver.store.repo import Person
from tests.helpers import FixedClock

TZ = ZoneInfo("Europe/Copenhagen")
LAT, LON = 57.05, 9.92
NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
CLOCK = FixedClock(NOW)


@dataclass(frozen=True)
class Ev:
    id: str
    summary: str
    start: str
    end: str
    all_day: bool = False


def timed(id: str, title: str, start: str, hours: float = 2) -> Ev:
    s = datetime.fromisoformat(start)
    return Ev(id, title, start, (s + timedelta(hours=hours)).isoformat())


def jonas(month: int = 12, day: int = 20) -> Person:
    return Person(1, "Jonas Berg", month, day, 1990, None, NOW)


def forecast() -> list[ForecastHour]:
    first = NOW.replace(minute=0)
    return [ForecastHour(first + timedelta(hours=i), 3.0 + i, 0.2, 15.0) for i in range(48)]


def build(event: Ev, history: list[Ev] | None = None, people: list[Person] | None = None):  # type: ignore[no-untyped-def]
    return build_dossier(event, history or [], people or [], forecast(), CLOCK, TZ, LAT, LON)


def test_normalise_tricky_titles() -> None:
    assert normalise_title("Dinner Jonas") == "dinner jonas"
    assert normalise_title("Dinner w/ Jonas 2") == "dinner jonas"
    assert normalise_title("  Møde!! ") == "møde"
    assert normalise_title("MØDE (3)") == "møde"
    assert normalise_title("2024") == ""


def test_recurring_title_fills_previous() -> None:
    event = timed("e", "Dinner Jonas", "2026-12-03T18:00:00+01:00")
    history = [
        timed("a", "Dinner w/ Jonas 2", "2026-08-20T18:00:00+02:00", 3),
        timed("b", "dinner jonas", "2026-10-01T18:00:00+02:00", 2),
        timed("c", "Dinner Lise", "2026-11-01T18:00:00+01:00"),
        event,  # the event itself never counts
    ]
    d = build(event, history)
    assert d.previous is not None
    assert d.previous.count == 2
    assert d.previous.last_date.isoformat() == "2026-10-01"
    assert d.previous.days_ago == 61
    assert d.previous.typical_minutes == 150
    assert d.birthday is None


def test_new_title_shows_only_weather() -> None:
    event = timed("e", "Pottery", "2026-12-02T10:00:00+01:00")
    d = build(event, [timed("a", "Dinner Jonas", "2026-08-20T18:00:00+02:00")])
    assert d.previous is None and d.birthday is None
    assert d.weather is not None
    assert d.weather.temp_c == 3.0 + 24  # 09:00 UTC tomorrow
    assert d.weather.sunset is not None and d.weather.sunset.hour == 15


def test_name_matches_birthday() -> None:
    event = timed("e", "Dinner Jonas", "2026-12-12T18:00:00+01:00")
    d = build(event, people=[jonas()])
    assert d.birthday is not None
    assert d.birthday.name == "Jonas Berg"
    assert d.birthday.days_after_event == 8
    assert d.birthday.turning == 36


def test_name_must_be_whole_word_and_birthday_wraps_year() -> None:
    assert (
        build(timed("e", "Jonasson", "2026-12-02T10:00:00+01:00"), people=[jonas()]).birthday
        is None
    )
    d = build(timed("e", "Jonas", "2026-12-25T10:00:00+01:00"), people=[jonas()])
    assert d.birthday is not None and d.birthday.birthday.year == 2027


def test_nothing_matches_is_empty_not_error() -> None:
    event = timed("e", "Dentist", "2027-03-01T10:00:00+01:00")  # outside the forecast window
    assert build(event).empty


def test_all_day_event_has_no_weather() -> None:
    event = Ev("e", "Ferie", "2026-12-02", "2026-12-03", True)
    history = [Ev("a", "Ferie", "2026-07-01", "2026-07-08", True)]
    d = build(event, history)
    assert d.weather is None
    assert d.previous is not None and d.previous.typical_minutes is None


def test_past_event_has_no_weather_but_keeps_previous() -> None:
    event = timed("e", "Dinner Jonas", "2026-11-30T18:00:00+01:00")
    d = build(event, [timed("a", "Dinner Jonas", "2026-09-01T18:00:00+02:00")])
    assert d.weather is None
    assert d.previous is not None and d.previous.count == 1


def test_later_occurrences_are_not_previous() -> None:
    event = timed("e", "Dinner Jonas", "2026-12-03T18:00:00+01:00")
    assert build(event, [timed("a", "Dinner Jonas", "2026-12-10T18:00:00+01:00")]).previous is None


def test_a_price_tag_alone_makes_the_dossier_non_empty() -> None:
    from dataclasses import replace

    from homeserver.price_tags import PriceTag

    event = timed("e", "Dentist", "2027-03-01T10:00:00+01:00")
    assert replace(build(event), price=PriceTag(340.0, 210.0, 480.0, 3)).empty is False
