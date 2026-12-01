import pytest

from homeserver.sources.base import NON_REPLAYABLE, NON_REPLAYABLE_REASONS, is_replayable


class _Named:
    def __init__(self, name: str) -> None:
        self.name = name


@pytest.mark.parametrize(
    "name", ["todoist", "checkin", "network", "commute", "server", "weather", "fuel"]
)
def test_observe_only_sources_are_marked_with_a_reason(name: str) -> None:
    assert name in NON_REPLAYABLE
    assert NON_REPLAYABLE_REASONS[name].strip()
    assert not is_replayable(_Named(name))


@pytest.mark.parametrize("name", ["garmin", "gcal", "electricity"])
def test_backfillable_sources_stay_replayable(name: str) -> None:
    assert name not in NON_REPLAYABLE
    assert is_replayable(_Named(name))


def test_garmin_and_calendar_can_backfill() -> None:
    from homeserver.sources.garmin.source import GarminSource
    from homeserver.sources.gcal.source import GcalSource

    assert callable(getattr(GarminSource, "backfill", None))
    assert callable(getattr(GcalSource, "backfill", None))
