from datetime import UTC, date, datetime, timedelta

from homeserver.core.config import Settings
from homeserver.queries import PriceHour, cheapest_window, get_prices
from homeserver.sources.base import Record, SourceStatus
from tests.helpers import FixedClock


def hours(start: datetime, prices: list[float]) -> list[PriceHour]:
    return [PriceHour(start + timedelta(hours=i), p) for i, p in enumerate(prices)]


H0 = datetime(2026, 11, 22, 0, 0, tzinfo=UTC)


def test_cheapest_window_average_and_bounds() -> None:
    window = cheapest_window(hours(H0, [5, 4, 1, 2, 9]), 2)

    assert window is not None
    assert window.start == H0 + timedelta(hours=2)
    assert window.end == H0 + timedelta(hours=4)
    assert window.average_dkk_per_kwh == 1.5


def test_equal_prices_earliest_window_wins() -> None:
    window = cheapest_window(hours(H0, [2, 2, 2, 2]), 2)

    assert window is not None
    assert window.start == H0


def test_window_longer_than_data_is_none() -> None:
    assert cheapest_window(hours(H0, [1, 2]), 3) is None
    assert cheapest_window([], 1) is None


def test_window_does_not_span_a_gap() -> None:
    data = hours(H0, [1, 1]) + hours(H0 + timedelta(hours=5), [3, 3])

    window = cheapest_window(data, 3)

    assert window is None


def test_window_on_dst_change_day_has_25_hours() -> None:
    # 2026-10-25 in Copenhagen has 25 hours; 22:00Z the day before to 22:00Z is 24, +1 for DST.
    start = datetime(2026, 10, 24, 22, 0, tzinfo=UTC)
    prices = [3.0] * 25
    prices[24] = 0.5
    prices[23] = 0.5

    window = cheapest_window(hours(start, prices), 2)

    assert window is not None
    assert window.start == start + timedelta(hours=23)
    assert window.end == start + timedelta(hours=25)


class PriceRepo:
    def __init__(self, records: list[Record], status: SourceStatus | None = None) -> None:
        self.records = records
        self.status = status
        self.range: tuple[datetime, datetime] | None = None

    def latest_record(self, source: str, kind: str) -> Record | None:
        return self.records[-1] if self.records else None

    def list_records_between(
        self, source: str, kind: str, start: datetime, end: datetime
    ) -> list[Record]:
        self.range = (start, end)
        return [r for r in self.records if start <= r.observed_at < end]

    def get_status(self, source: str) -> SourceStatus | None:
        return self.status


def record(at: datetime, price: float) -> Record:
    return Record("electricity", "spot_price", at.isoformat(), {"dkk_per_kwh": price}, at)


def settings() -> Settings:
    return Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0)


def test_get_prices_uses_local_day_bounds_and_aggregates_quarters() -> None:
    # Local day 2026-11-22 (CET) is 2026-11-21T23:00Z .. 2026-11-22T23:00Z.
    day_start = datetime(2026, 11, 21, 23, 0, tzinfo=UTC)
    records = [record(day_start - timedelta(hours=1), 99.0)]
    for h in range(3):
        for q in range(4):
            records.append(record(day_start + timedelta(hours=h, minutes=15 * q), h + q / 10))
    records.append(record(day_start + timedelta(hours=24), 99.0))
    repo = PriceRepo(records, SourceStatus("electricity", day_start, None, day_start))
    clock = FixedClock(day_start + timedelta(hours=1, minutes=20))

    result = get_prices(repo, settings(), clock, date(2026, 11, 22), 2)  # type: ignore[arg-type]

    assert result is not None
    assert repo.range == (day_start, day_start + timedelta(hours=24))
    assert [h.dkk_per_kwh for h in result.hours] == [0.15, 1.15, 2.15]
    assert result.current == result.hours[1]
    assert result.cheapest == result.hours[0]
    assert result.most_expensive == result.hours[2]
    assert result.cheapest_window is not None
    assert result.cheapest_window.start == day_start
    assert result.window_hours == 2


def test_get_prices_none_without_any_data() -> None:
    assert get_prices(PriceRepo([]), settings(), FixedClock(), None, 3) is None  # type: ignore[arg-type]


def test_stale_follows_max_age() -> None:
    at = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)
    repo = PriceRepo([record(at, 1.0)], SourceStatus("electricity", at, None, at))
    s = settings()
    limit = timedelta(minutes=s.electricity_max_age_minutes)

    fresh = get_prices(repo, s, FixedClock(at + limit), date(2026, 11, 22), 1)  # type: ignore[arg-type]
    old = get_prices(repo, s, FixedClock(at + limit + timedelta(seconds=1)), date(2026, 11, 22), 1)  # type: ignore[arg-type]

    assert fresh is not None and fresh.stale is False and fresh.as_of == at
    assert old is not None and old.stale is True


def test_window_across_local_dst_change_uses_absolute_time() -> None:
    from zoneinfo import ZoneInfo

    tz = ZoneInfo("Europe/Copenhagen")
    start = datetime(2026, 10, 24, 22, 0, tzinfo=UTC)
    # Local wall clock: 00:00 .. 02:00 (CEST), 02:00 (CET again), 03:00 ...
    local = [PriceHour((start + timedelta(hours=i)).astimezone(tz), 1.0) for i in range(5)]

    window = cheapest_window(local, 4)

    assert window is not None
    assert window.end.astimezone(UTC) == start + timedelta(hours=4)


def test_back_hours_returns_the_trailing_hours_and_all_known_future_hours() -> None:
    now = datetime(2026, 11, 22, 12, 20, tzinfo=UTC)
    first = datetime(2026, 11, 20, 0, 0, tzinfo=UTC)
    records = [record(first + timedelta(hours=h), 1.0 + h) for h in range(0, 100)]
    repo = PriceRepo(records, SourceStatus("electricity", now, None, now))

    result = get_prices(repo, settings(), FixedClock(now), None, 3, back_hours=48)  # type: ignore[arg-type]

    assert result is not None
    # 12:00Z minus 48 h is 2026-11-20 12:00Z; the data runs on to the end of the next home day.
    assert result.hours[0].start.astimezone(UTC) == datetime(2026, 11, 20, 12, tzinfo=UTC)
    assert result.hours[-1].start.astimezone(UTC) == datetime(2026, 11, 23, 22, tzinfo=UTC)
    assert result.current is not None
    assert result.current.start.astimezone(UTC) == datetime(2026, 11, 22, 12, tzinfo=UTC)
    # Prices rise with time, so the cheapest 3 h of the whole range are its first three.
    assert result.cheapest_window is not None
    assert result.cheapest_window.start.astimezone(UTC) == datetime(2026, 11, 20, 12, tzinfo=UTC)
