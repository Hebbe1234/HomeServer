import pytest

from homeserver.box_pet import Signals, box_pet

HEALTHY = Signals(
    have_metrics=True,
    backup_age_hours=3.0,
    load_per_core=0.2,
    memory_available_percent=50.0,
    failed_units=0,
    max_disk_percent=40.0,
)


def with_(**over: object) -> Signals:
    return Signals(**{**vars(HEALTHY), **over})


def test_healthy_is_happy_without_cause() -> None:
    pet = box_pet(HEALTHY)
    assert pet.mood == "happy" and pet.cause is None
    assert [(m.name, m.ok) for m in pet.meters] == [
        ("fed", True),
        ("rested", True),
        ("clean", True),
        ("well", True),
    ]


@pytest.mark.parametrize(
    ("over", "mood", "cause"),
    [
        ({"backup_age_hours": 72.0}, "hungry", "hungry: backup 3 days old"),
        ({"backup_age_hours": 30.0}, "hungry", "hungry: backup 30 h old"),
        ({"backup_age_hours": None, "backup_missing": True}, "hungry", "hungry: no backup found"),
        ({"load_per_core": 2.5}, "sleepy", "sleepy: CPU load 2.5 per core"),
        ({"memory_available_percent": 5.0}, "sleepy", "sleepy: only 5% memory free"),
        ({"failed_units": 2}, "dirty", "dirty: 2 failed systemd units"),
        ({"failed_units": 1}, "dirty", "dirty: 1 failed systemd unit"),
        ({"max_disk_percent": 71.0}, "dirty", "dirty: disk 71% full"),
        ({"stale_sources": ["todoist"]}, "unwell", "unwell: stale source: todoist"),
        ({"stale_sources": ["b", "a"]}, "unwell", "unwell: stale sources: a, b"),
        (
            {"stale_sources": ["e", "d", "c", "b", "a"]},
            "unwell",
            "unwell: stale sources: a, b, c and 2 more",
        ),
        ({"metrics_stale": True}, "unwell", "unwell: server metrics are stale"),
    ],
)
def test_single_failure_has_its_own_mood_and_cause(
    over: dict[str, object], mood: str, cause: str
) -> None:
    pet = box_pet(with_(**over))
    assert (pet.mood, pet.cause) == (mood, cause)


def test_boundaries() -> None:
    pet = box_pet(with_(backup_age_hours=26.0, load_per_core=1.0, memory_available_percent=15.0))
    assert pet.mood == "happy"
    assert box_pet(with_(max_disk_percent=70.0)).mood == "dirty"


def test_worst_meter_wins_and_cause_mentions_the_others() -> None:
    pet = box_pet(with_(load_per_core=3.0, backup_age_hours=72.0, stale_sources=["x"]))
    assert pet.mood == "unwell"
    assert pet.cause == (
        "unwell: stale source: x; also hungry (backup 3 days old), sleepy (CPU load 3.0 per core)"
    )


def test_order_hungry_over_dirty_over_sleepy() -> None:
    assert box_pet(with_(backup_age_hours=99.0, failed_units=1, load_per_core=3.0)).mood == "hungry"
    assert box_pet(with_(failed_units=1, load_per_core=3.0)).mood == "dirty"


def test_no_metrics_is_unknown_not_an_error() -> None:
    pet = box_pet(Signals(have_metrics=False))
    assert pet.mood == "unknown" and pet.cause
    assert all(m.ok is None for m in pet.meters)


def test_missing_inputs_are_unknown_meters_not_low() -> None:
    pet = box_pet(Signals(have_metrics=True))
    assert pet.mood == "happy"
    assert {m.name: m.ok for m in pet.meters} == {
        "fed": None,
        "rested": None,
        "clean": None,
        "well": True,
    }
