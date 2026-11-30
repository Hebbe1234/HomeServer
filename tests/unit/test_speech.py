from datetime import UTC, date, datetime

import pytest

from homeserver.api.brief import (
    Brief,
    BriefItemOut,
    BriefSections,
    BriefWeatherOut,
    ScheduleEntry,
    SectionWeather,
)
from homeserver.speech import date_words, number_words, speakable, speakable_brief, time_words


@pytest.mark.parametrize(
    ("n", "words"),
    [
        (0, "zero"),
        (7, "seven"),
        (13, "thirteen"),
        (21, "twenty-one"),
        (100, "one hundred"),
        (250, "two hundred and fifty"),
        (-3, "minus three"),
        (1250, "one thousand two hundred and fifty"),
    ],
)
def test_number_words(n: int, words: str) -> None:
    assert number_words(n) == words


@pytest.mark.parametrize(
    ("hour", "minute", "words"),
    [
        (7, 40, "seven forty"),
        (7, 0, "seven o'clock"),
        (7, 5, "seven oh five"),
        (0, 0, "midnight"),
        (12, 0, "noon"),
        (14, 30, "two thirty in the afternoon"),
        (19, 15, "seven fifteen in the evening"),
        (22, 0, "ten at night"),
        (0, 30, "twelve thirty at night"),
    ],
)
def test_time_words(hour: int, minute: int, words: str) -> None:
    assert time_words(hour, minute) == words


def test_date_words() -> None:
    assert date_words(date(2026, 11, 30)) == "Monday, the thirtieth of November"


def test_speakable_expands_units_times_and_numbers() -> None:
    assert (
        speakable("-2 C, wind 13 km/h") == "minus two degrees, wind thirteen kilometres per hour."
    )
    assert speakable("Power: cheapest 22:00-00:00.") == (
        "Power: cheapest between ten at night and midnight."
    )
    assert speakable("First up: 07:40 Standup") == "First up: seven forty Standup."
    assert speakable("Commute: about 25 min before 08:00.") == (
        "Commute: about twenty-five minutes before eight o'clock."
    )
    assert speakable("+3 more") == "three more."
    assert speakable("Polen (all day)") == "Polen, all day."
    assert speakable("21.5 C") == "twenty-one point five degrees."


def _brief(**kw) -> Brief:
    sections = BriefSections(
        lead="First up: 07:40 Standup.",
        weather=SectionWeather(
            temperature_c=1,
            weather_code=3,
            condition="overcast",
            wind_kmh=13,
            high_c=2,
            low_c=-1,
            hint="warm",
        ),
        schedule=[
            ScheduleEntry(time="07:40", title="Standup", kind="event"),
            ScheduleEntry(time=None, title="Polen", kind="event"),
            ScheduleEntry(time=None, title="Read", kind="task"),
        ],
        heads_up=["Birthday: Anna in 2 days.", "Power: cheapest 22:00-00:00."],
    )
    args = {
        "date": date(2026, 11, 30),
        "weather": BriefWeatherOut(temperature_c=1, weather_code=3),
        "events": [BriefItemOut(time="07:40", title="Standup")],
        "tasks_due": [],
        "tasks_overdue_count": 0,
        "library_due_soon": [],
        "sections_missing": [],
        "text": "x",
        "as_of": datetime(2026, 11, 30, 5, tzinfo=UTC),
        "sections": sections,
    }
    return Brief(**{**args, **kw})


def test_speakable_brief_sample() -> None:
    text = speakable_brief(_brief())
    assert text.startswith("Good morning. Today is Monday, the thirtieth of November.")
    assert "First up: seven forty Standup." in text
    assert "Right now it is one degrees, overcast." in text
    assert "the low minus one degrees" in text
    assert "Wind thirteen kilometres per hour." in text
    assert "Dress warm." in text
    assert "task, Read" in text
    assert "Polen, all day." in text
    assert "Anna in two days." in text
    assert "between ten at night and midnight" in text
    assert text.endswith("Have a good day.")
    assert not any(ch.isdigit() for ch in text)


def test_speakable_brief_is_deterministic_and_trims_to_length() -> None:
    entries = [
        ScheduleEntry(time=f"{h:02d}:15", title="Meeting " + "word " * 12, kind="event")
        for h in range(8, 20)
    ]
    sections = _brief().sections.model_copy(
        update={"schedule": entries, "heads_up": ["Library: 2 loans, next due in 3 days."] * 6}
    )
    long = _brief(sections=sections, sections_missing=["gcal"])
    a = speakable_brief(long)
    assert a == speakable_brief(long)
    assert len(a.split()) <= 230
    assert a.endswith("Have a good day.")


def test_missing_sources_and_no_weather() -> None:
    sections = _brief().sections.model_copy(
        update={"weather": None, "schedule": [], "heads_up": []}
    )
    text = speakable_brief(_brief(sections=sections, sections_missing=["weather", "gcal"]))
    assert "I have no current data from weather, gcal." in text
    assert "Right now" not in text
