from datetime import date, timedelta

import pytest

from homeserver.rhythms import detect_overdue, normalise

TODAY = date(2026, 11, 29)


def _every(title: str, gaps: list[int], last_ago: int) -> list[tuple[str, date]]:
    """Occurrences with the given gaps between them, the last one `last_ago` days before TODAY."""
    day = TODAY - timedelta(days=last_ago)
    days = [day]
    for gap in reversed(gaps):
        day -= timedelta(days=gap)
        days.append(day)
    return [(title, d) for d in sorted(days)]


@pytest.mark.parametrize(
    ("name", "gaps", "last_ago", "flagged"),
    [
        ("regular overdue", [42, 42, 42, 42], 60, True),
        ("noisy but steady", [40, 45, 42, 39, 44], 70, True),
        ("regular not yet overdue", [42, 42, 42], 40, False),
        ("stopped long ago", [30, 30, 30, 30], 200, True),
        ("too few occurrences", [42], 90, False),
        ("irregular", [10, 120, 15, 200], 400, False),
        ("too frequent", [3, 3, 3, 3], 30, False),
        ("too rare", [500, 500, 500], 900, False),
    ],
)
def test_calendar_rhythms(name: str, gaps: list[int], last_ago: int, flagged: bool) -> None:
    result = detect_overdue(_every("Haircut", gaps, last_ago), [], TODAY)
    assert bool(result) is flagged, name


def test_haircut_every_42_days_60_days_ago_has_ratio_about_1_4() -> None:
    [rhythm] = detect_overdue(_every("Haircut", [42, 42, 42], 60), [], TODAY)
    assert rhythm.title == "Haircut"
    assert rhythm.typical_days == 42
    assert rhythm.last_seen == TODAY - timedelta(days=60)
    assert rhythm.overdue_ratio == pytest.approx(1.43, abs=0.01)
    assert rhythm.source == "calendar"


def test_titles_with_times_digits_and_names_cluster_together() -> None:
    days = [TODAY - timedelta(days=d) for d in (200, 158, 116, 74)]
    titles = ["Haircut 10:00", "haircut with Anna", "Haircut (2)", "HAIRCUT"]
    result = detect_overdue(list(zip(titles, days, strict=True)), [], TODAY)
    assert [r.typical_days for r in result] == [42]


def test_different_titles_stay_apart() -> None:
    occ = _every("Haircut", [42, 42, 42], 60) + _every("Dentist", [180, 180, 180], 400)
    assert sorted(r.title for r in detect_overdue(occ, [], TODAY)) == ["Dentist", "Haircut"]


def test_most_overdue_first() -> None:
    occ = _every("Haircut", [42, 42, 42], 60) + _every("Car service", [100, 100, 100], 500)
    assert [r.title for r in detect_overdue(occ, [], TODAY)] == ["Car service", "Haircut"]


def test_same_day_duplicates_count_once() -> None:
    occ = _every("Haircut", [42, 42], 60) * 2
    assert len(detect_overdue(occ, [], TODAY)) == 1


def test_todoist_is_the_fallback_when_calendar_has_too_few() -> None:
    calendar = _every("Haircut", [42], 60)
    todoist = _every("Haircut", [42, 42, 42], 60)
    [rhythm] = detect_overdue(calendar, todoist, TODAY)
    assert rhythm.source == "todoist"


def test_calendar_wins_over_todoist_for_the_same_cluster() -> None:
    occ = _every("Haircut", [42, 42, 42], 60)
    result = detect_overdue(occ, occ, TODAY)
    assert [r.source for r in result] == ["calendar"]


def test_future_occurrences_are_ignored() -> None:
    occ = [*_every("Haircut", [42, 42, 42], 60), ("Haircut", TODAY + timedelta(days=3))]
    assert len(detect_overdue(occ, [], TODAY)) == 1


def test_normalise_strips_noise() -> None:
    assert normalise("Dentist 14:30 - Dr. Smith") == frozenset({"dentist"})
    assert normalise("") == frozenset()


def test_skipped_days_do_not_count_towards_overdue_ratio() -> None:
    occurrences = _every("Haircut", [42, 42, 42], 60)
    [plain] = detect_overdue(occurrences, [], TODAY)
    skip = {TODAY - timedelta(days=n) for n in range(5, 20)}  # 15 days without data
    [skipped] = detect_overdue(occurrences, [], TODAY, 0, skip_calendar=skip)
    assert skipped.overdue_ratio == round((60 - 15) / 42, 2)
    assert skipped.overdue_ratio < plain.overdue_ratio
    assert detect_overdue(occurrences, [], TODAY, 0, skip_todoist=skip)[0].overdue_ratio == (
        plain.overdue_ratio
    )
