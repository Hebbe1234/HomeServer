from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from homeserver.queries import commute_slot, commute_verdict

TZ = ZoneInfo("Europe/Copenhagen")


@pytest.mark.parametrize(
    ("latest", "typical", "samples", "expected"),
    [
        (1800, 1200, 4, "learning"),
        (1800, None, 9, "learning"),
        (1800, 1200, 5, "much_slower"),  # +10 min, +50 %
        (1680, 1200, 5, "much_slower"),  # exactly +8 min and +40 %
        (1679, 1200, 5, "slower"),  # just under both much_slower thresholds
        (1380, 1200, 5, "normal"),  # exactly +3 min but only +15 %
        (1440, 1200, 5, "slower"),  # +4 min and +20 %
        (1439, 1200, 5, "normal"),  # +3 min 59 s but 19.9 %
        (3000, 2400, 5, "slower"),  # +10 min but only +25 %: slower, not much_slower
        (1200, 1200, 5, "normal"),
        (1021, 1200, 5, "normal"),
        (1020, 1200, 5, "lighter"),  # -3 min
        (600, 1200, 9, "lighter"),
    ],
)
def test_verdict(latest: int, typical: float | None, samples: int, expected: str) -> None:
    assert commute_verdict(latest, typical, samples) == expected


def test_slot_bucketing() -> None:
    assert commute_slot(datetime(2026, 11, 24, 0, 0, tzinfo=TZ)) == 0
    assert commute_slot(datetime(2026, 11, 24, 7, 29, tzinfo=TZ)) == 14
    assert commute_slot(datetime(2026, 11, 24, 7, 30, tzinfo=TZ)) == 15
    assert commute_slot(datetime(2026, 11, 24, 23, 59, tzinfo=TZ)) == 47
