from pathlib import Path

import pytest

from homeserver.core.config import Settings
from homeserver.priorities import (
    Area,
    CompletedTask,
    Rulebook,
    RulebookError,
    hours_per_area,
    load_rulebook,
    parse_rulebook,
)
from homeserver.sources.gcal.client import GcalEvent

VALID = """
areas:
  work:
    keywords: [Standup, meeting]
    todoist_labels: [job]
  reading:
    keywords: [book club]
    todoist_labels: [read]
    goal_ids: [1, 2]
  health:
    keywords: [therapy]
    private: true
"""


def _ev(summary: str, start: str, end: str, all_day: bool = False) -> GcalEvent:
    return GcalEvent(id=summary, summary=summary, start=start, end=end, all_day=all_day)


def _timed(summary: str, hours: float = 1.0) -> GcalEvent:
    minutes = int(hours * 60)
    end = f"2026-12-01T{9 + minutes // 60:02d}:{minutes % 60:02d}:00+01:00"
    return _ev(summary, "2026-12-01T09:00:00+01:00", end)


def test_parse_valid() -> None:
    book = parse_rulebook(VALID)
    assert [a.name for a in book.areas] == ["work", "reading", "health"]
    assert book.areas[1].goal_ids == (1, 2)
    assert book.areas[2].private is True
    assert book.areas[0].private is False


def test_parse_blank_is_empty_rulebook() -> None:
    assert parse_rulebook("").areas == ()
    assert parse_rulebook("  \n").areas == ()


@pytest.mark.parametrize(
    "text",
    [
        "areas: [unclosed",
        "- just\n- a list",
        "areas: 3",
        "areas:\n  work: 3",
        "areas:\n  work:\n    keywords: nope",
        "areas:\n  work:\n    keywords: [1]",
        "areas:\n  work:\n    goal_ids: [x]",
        "areas:\n  work:\n    private: maybe",
        "areas:\n  work:\n    colour: red",
    ],
)
def test_parse_malformed(text: str) -> None:
    with pytest.raises(RulebookError):
        parse_rulebook(text)


def test_load_rulebook_blank_path_is_off() -> None:
    assert load_rulebook(None) is None
    assert load_rulebook("") is None
    assert load_rulebook("  ") is None


def test_load_rulebook_missing_file(tmp_path: Path) -> None:
    with pytest.raises(RulebookError, match=r"nope\.yaml"):
        load_rulebook(str(tmp_path / "nope.yaml"))


def test_load_rulebook_reads_file(tmp_path: Path) -> None:
    path = tmp_path / "p.yaml"
    path.write_text(VALID)
    book = load_rulebook(str(path))
    assert book is not None
    assert len(book.areas) == 3


def test_load_rulebook_names_file_on_bad_yaml(tmp_path: Path) -> None:
    path = tmp_path / "p.yaml"
    path.write_text("areas: [")
    with pytest.raises(RulebookError, match=r"p\.yaml"):
        load_rulebook(str(path))


def test_unknown_goal_ids_are_an_error() -> None:
    book = parse_rulebook(VALID)
    book.check_goal_ids({1, 2, 3})
    with pytest.raises(RulebookError, match=r"reading.*2"):
        book.check_goal_ids({1})


def test_keyword_match_is_case_insensitive_substring() -> None:
    book = parse_rulebook(VALID)
    result = hours_per_area([_timed("Weekly STANDUP sync", 0.5)], [], book)
    assert result.hours == {"work": 0.5}


def test_first_matching_area_wins() -> None:
    book = parse_rulebook(VALID)
    # matches both "meeting" (work) and "book club" (reading): work is listed first
    result = hours_per_area([_timed("Book club meeting")], [], book)
    assert result.hours == {"work": 1.0}
    assert result.goal_linked_hours == 0.0


def test_all_day_events_ignored() -> None:
    book = parse_rulebook(VALID)
    ev = _ev("Standup", "2026-12-01", "2026-12-02", all_day=True)
    result = hours_per_area([ev], [], book)
    assert result.hours == {}
    assert result.unmapped_hours == 0.0


def test_unmapped_time_reported() -> None:
    book = parse_rulebook(VALID)
    result = hours_per_area([_timed("Dentist", 1.5), _timed("Standup")], [], book)
    assert result.unmapped_hours == 1.5
    assert result.hours == {"work": 1.0}


def test_private_area_excluded_everywhere() -> None:
    book = parse_rulebook(VALID)
    task = CompletedTask(content="Book therapy", labels=(), duration_minutes=60)
    result = hours_per_area([_timed("Therapy session", 2)], [task], book)
    assert result.hours == {}
    assert result.unmapped_hours == 0.0
    assert result.tasks_without_hours == 0
    assert "health" not in repr(result)


def test_goal_linked_hours() -> None:
    book = parse_rulebook(VALID)
    result = hours_per_area([_timed("Book club", 2), _timed("Standup")], [], book)
    assert result.hours == {"reading": 2.0, "work": 1.0}
    assert result.goal_linked_hours == 2.0


def test_task_matches_label_or_keyword_with_duration() -> None:
    book = parse_rulebook(VALID)
    tasks = [
        CompletedTask(content="Chapter 3", labels=("Read",), duration_minutes=30),
        CompletedTask(content="Plan the meeting", labels=(), duration_minutes=45),
        CompletedTask(content="Buy milk", labels=(), duration_minutes=15),
    ]
    result = hours_per_area([], tasks, book)
    assert result.hours == {"reading": 0.5, "work": 0.75}
    assert result.unmapped_hours == 0.25
    assert result.goal_linked_hours == 0.5


def test_task_without_duration_counted_not_timed() -> None:
    book = parse_rulebook(VALID)
    tasks = [
        CompletedTask(content="x", labels=("job",), duration_minutes=None),
        CompletedTask(content="y", labels=(), duration_minutes=None),
    ]
    result = hours_per_area([], tasks, book)
    assert result.hours == {}
    assert result.unmapped_hours == 0.0
    assert result.tasks_without_hours == 2


def test_areas_without_time_are_absent_and_empty_rulebook_is_all_unmapped() -> None:
    result = hours_per_area([_timed("Anything")], [], Rulebook(areas=()))
    assert result.hours == {}
    assert result.unmapped_hours == 1.0


def test_area_model_defaults() -> None:
    area = Area(name="a", keywords=(), todoist_labels=(), goal_ids=(), private=False)
    assert area.name == "a"


def test_malformed_priorities_file_stops_startup(tmp_path: Path) -> None:
    from homeserver.main import create_app

    path = tmp_path / "p.yaml"
    path.write_text("areas: [")
    with pytest.raises(RulebookError, match=r"p\.yaml"):
        create_app(
            Settings(
                database_url="postgresql+psycopg://u:p@localhost/db",
                home_lat=1,
                home_lon=2,
                priorities_file=str(path),
            )
        )
