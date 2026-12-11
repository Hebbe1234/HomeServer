from datetime import UTC, datetime, timedelta

from homeserver.dead_series import (
    MAX_CANDIDATES,
    SeriesInstance,
    find_dead_series,
    instances_from_records,
)
from homeserver.sources.base import Record

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def series(sid: str, statuses: list[str], *, last_days_ago: int = 3) -> list[SeriesInstance]:
    """Weekly instances in order, the newest `last_days_ago` days before NOW."""
    n = len(statuses)
    return [
        SeriesInstance(sid, NOW - timedelta(days=last_days_ago + 7 * (n - 1 - i)), status)
        for i, status in enumerate(statuses)
    ]


def test_three_of_five_cancelled_is_dying() -> None:
    inst = series("gym", ["confirmed", "cancelled", "confirmed", "cancelled", "cancelled"])
    [c] = find_dead_series(inst, {"gym": "Thursday Gym"}, {}, NOW)
    assert c.series_id == "gym"
    assert c.bad == 3 and c.window == 5
    assert c.evidence == "Thursday Gym: 3 of the last 5 cancelled, last held 2 weeks ago"


def test_two_of_five_is_not_dying() -> None:
    inst = series("gym", ["confirmed", "cancelled", "confirmed", "cancelled", "confirmed"])
    assert find_dead_series(inst, {}, {}, NOW) == []


def test_moved_counts_with_cancelled() -> None:
    inst = series("gym", ["confirmed", "moved", "confirmed", "cancelled", "moved"])
    [c] = find_dead_series(inst, {"gym": "Gym"}, {}, NOW)
    assert c.bad == 3
    assert c.evidence.startswith("Gym: 3 of the last 5 cancelled or moved")


def test_only_moved_wording() -> None:
    inst = series("gym", ["confirmed", "moved", "moved", "moved", "confirmed"])
    [c] = find_dead_series(inst, {"gym": "Gym"}, {}, NOW)
    assert c.evidence.startswith("Gym: 3 of the last 5 moved")


def test_fewer_than_five_instances_ignored() -> None:
    inst = series("gym", ["cancelled"] * 4)
    assert find_dead_series(inst, {}, {}, NOW) == []


def test_only_last_five_count() -> None:
    inst = series("gym", ["cancelled"] * 3 + ["confirmed"] * 5)
    assert find_dead_series(inst, {}, {}, NOW) == []


def test_stale_last_held_is_dying_exactly_at_five_weeks() -> None:
    # one later instance is cancelled (1 of 5 bad), the last held one is exactly 35 days old
    inst = series("a", ["confirmed"] * 4 + ["cancelled"], last_days_ago=28)
    [c] = find_dead_series(inst, {"a": "A"}, {}, NOW)
    assert c.bad == 1
    assert c.evidence == "A: 1 of the last 5 cancelled, last held 5 weeks ago"
    # 34 days is under the threshold
    inst = series("a", ["confirmed"] * 4 + ["cancelled"], last_days_ago=27)
    assert find_dead_series(inst, {}, {}, NOW) == []


def test_old_series_with_nothing_after_last_held_is_not_dying() -> None:
    # the last instance was held 6 weeks ago and none came after: the series simply ended
    assert find_dead_series(series("a", ["confirmed"] * 5, last_days_ago=42), {}, {}, NOW) == []


def test_future_instances_ignored() -> None:
    inst = series("gym", ["cancelled"] * 5, last_days_ago=-14)  # all but 2 in the future
    assert find_dead_series(inst, {}, {}, NOW) == []


def test_silenced_series_skipped_until_expiry() -> None:
    inst = series("gym", ["cancelled"] * 5)
    assert find_dead_series(inst, {}, {"gym": NOW + timedelta(seconds=1)}, NOW) == []
    assert len(find_dead_series(inst, {}, {"gym": NOW}, NOW)) == 1


def test_never_held_evidence() -> None:
    inst = series("gym", ["cancelled"] * 5)
    [c] = find_dead_series(inst, {"gym": "Gym"}, {}, NOW)
    assert c.last_held is None
    assert c.evidence == "Gym: 5 of the last 5 cancelled, none held in the window"


def test_name_falls_back_to_generic() -> None:
    inst = series("abc", ["cancelled"] * 5)
    assert find_dead_series(inst, {}, {}, NOW)[0].evidence.startswith("Recurring event: ")


def test_at_most_two_worst_first() -> None:
    inst: list[SeriesInstance] = []
    inst += series("a", ["confirmed", "confirmed", "cancelled", "cancelled", "cancelled"])
    inst += series("b", ["cancelled"] * 5)
    inst += series("c", ["confirmed", "cancelled", "cancelled", "cancelled", "cancelled"])
    got = find_dead_series(inst, {}, {}, NOW)
    assert MAX_CANDIDATES == 2
    assert [c.series_id for c in got] == ["b", "c"]


def test_instances_from_records() -> None:
    recs = [
        Record(
            "gcal",
            "series_instance",
            "e1",
            {
                "id": "e1",
                "series_id": "s",
                "original_start": "2026-12-04T17:00:00+01:00",
                "start": None,
                "status": "cancelled",
            },
            NOW,
        ),
        Record(
            "gcal",
            "series_instance",
            "e2",
            {
                "id": "e2",
                "series_id": "s",
                "original_start": "2026-11-27",
                "start": "2026-11-27",
                "status": "confirmed",
            },
            NOW,
        ),
        Record("gcal", "series_instance", "bad", {"series_id": "s"}, NOW),
    ]
    got = instances_from_records(recs)
    assert [(i.series_id, i.status) for i in got] == [("s", "confirmed"), ("s", "cancelled")]
    assert got[0].original_start == datetime(2026, 11, 27, tzinfo=UTC)
    assert got[1].original_start == datetime(2026, 12, 4, 16, 0, tzinfo=UTC)
