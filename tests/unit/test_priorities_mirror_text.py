from homeserver.priorities import Area, AreaHours, Rulebook
from homeserver.priorities_mirror import mirror_text

BOOK = Rulebook(
    areas=(
        Area("work", ("meeting",), (), (), False),
        Area("reading", ("book",), (), (1,), False),
        Area("running", ("run",), (), (2,), False),
        Area("health", ("therapy",), (), (3,), True),
    )
)


def test_states_goals_hours_and_goal_linked_hours() -> None:
    hours = AreaHours(
        hours={"reading": 4.0, "work": 41.0, "running": 2.0},
        unmapped_hours=12.5,
        goal_linked_hours=6.0,
        tasks_without_hours=0,
    )
    text = mirror_text("2026-12", hours, BOOK, {1, 2, 3})
    assert text == (
        "In 2026-12 you set 2 goals around reading and running. "
        "Hours by area: work 41 h, reading 4 h, running 2 h, unmapped 12.5 h. "
        "6 h went to areas linked to your goals."
    )


def test_private_area_goals_are_not_named_and_missing_goals_are_ignored() -> None:
    hours = AreaHours({"work": 1.0}, 0.0, 0.0, 2)
    text = mirror_text("2026-12", hours, BOOK, {3})
    assert "health" not in text
    assert text.startswith("In 2026-12 none of your goals is linked to an area.")
    assert "2 completed tasks had no duration" in text
    assert "0 h went to areas linked to your goals." in text


def test_single_goal_and_no_goals() -> None:
    hours = AreaHours({"reading": 1.0}, 0.0, 1.0, 1)
    assert "you set 1 goal around reading." in mirror_text("2026-12", hours, BOOK, {1})
    none = mirror_text("2026-12", hours, BOOK, set())
    assert none.startswith("In 2026-12 you have no active goals.")
    assert "1 completed task had no duration" in none
