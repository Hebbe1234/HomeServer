from datetime import UTC, date, datetime, timedelta

from homeserver.core.config import Settings
from homeserver.queries import get_fuel
from homeserver.sources.base import Record, SourceStatus
from tests.helpers import FixedClock


class FuelRepo:
    def __init__(self, records: list[Record], status: SourceStatus | None = None) -> None:
        self.records = records
        self.status = status

    def latest_record(self, source: str, kind: str) -> Record | None:
        assert (source, kind) == ("fuel", "petrol_price")
        return max(self.records, key=lambda r: r.observed_at, default=None)

    def list_records(self, source: str, kind: str, since: datetime | None = None) -> list[Record]:
        return sorted(
            (r for r in self.records if since is None or r.observed_at >= since),
            key=lambda r: r.observed_at,
        )

    def get_status(self, source: str) -> SourceStatus | None:
        return self.status


def record(at: datetime, price: float, label: str = "Ny Kærvej, Aalborg") -> Record:
    return Record(
        "fuel",
        "petrol_price",
        f"394-{at.date()}",
        {"station_id": 394, "label": label, "dkk_per_liter": price},
        at,
    )


def settings() -> Settings:
    return Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0)


NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


def test_none_without_any_price() -> None:
    assert get_fuel(FuelRepo([]), settings(), FixedClock(NOW), 14) is None  # type: ignore[arg-type]


def test_returns_the_last_days_oldest_first_with_today_as_current() -> None:
    records = [record(NOW - timedelta(days=d), 15.0 + d / 10) for d in (20, 13, 2, 0)]
    repo = FuelRepo(records, SourceStatus("fuel", NOW, None, NOW))

    result = get_fuel(repo, settings(), FixedClock(NOW), 14)  # type: ignore[arg-type]

    assert result is not None
    # 14 days ending today: Nov 11 .. Nov 24. The 20-day-old record is out.
    assert [(d.day, d.dkk_per_liter) for d in result.days] == [
        (date(2026, 11, 11), 15.0 + 1.3),
        (date(2026, 11, 22), 15.2),
        (date(2026, 11, 24), 15.0),
    ]
    assert result.current == result.days[-1]
    assert result.label == "Ny Kærvej, Aalborg"
    assert result.stale is False


def test_current_is_the_latest_price_even_when_older_than_today() -> None:
    repo = FuelRepo(
        [record(NOW - timedelta(days=3), 15.5)],
        SourceStatus("fuel", NOW - timedelta(days=3), None, None),
    )

    result = get_fuel(repo, settings(), FixedClock(NOW), 14)  # type: ignore[arg-type]

    assert result is not None
    assert result.current is not None and result.current.dkk_per_liter == 15.5
    assert result.stale is True  # older than fuel_max_age_minutes (a day)


def test_days_use_the_home_zone_date() -> None:
    late = datetime(2026, 11, 23, 23, 30, tzinfo=UTC)  # 00:30 on Nov 24 in Copenhagen
    repo = FuelRepo([record(late, 15.9)], SourceStatus("fuel", late, None, late))

    result = get_fuel(repo, settings(), FixedClock(NOW), 14)  # type: ignore[arg-type]

    assert result is not None
    assert result.days[0].day == date(2026, 11, 24)
