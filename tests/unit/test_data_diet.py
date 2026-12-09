from datetime import UTC, datetime, timedelta

from homeserver.data_diet import build_data_diet, fit_line
from homeserver.sources.base import Record

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
GB = 1_000_000_000


def _db(name: str, day: int, total: int, rows: int) -> Record:
    at = NOW - timedelta(days=day)
    payload = {"table": name, "total_bytes": total, "live_rows": rows, "day": at.date().isoformat()}
    return Record("data_diet", "db_size_sample", f"{name}|{day}", payload, at)


def _src(name: str, day: int, payload_bytes: int, rows: int) -> Record:
    at = NOW - timedelta(days=day)
    payload = {
        "source": name,
        "rows": rows,
        "payload_bytes": payload_bytes,
        "day": at.date().isoformat(),
    }
    return Record("data_diet", "records_source_sample", f"{name}|{day}", payload, at)


def _dump(day: int, size: int, seconds: int) -> Record:
    at = NOW - timedelta(days=day)
    return Record(
        "data_diet",
        "backup_size_sample",
        at.isoformat(),
        {"dump_bytes": size, "seconds": seconds},
        at,
    )


def test_fit_line_needs_three_points() -> None:
    assert fit_line([(0, 1), (1, 2)]) is None
    fit = fit_line([(0, 1), (1, 3), (2, 5)])
    assert fit is not None
    assert fit.slope_per_day == 2.0
    assert fit.at(3) == 7.0
    assert fit.sigma == 0.0


def test_fewer_than_three_samples_is_not_enough_data() -> None:
    diet = build_data_diet([_db("a", 7, GB, 1), _db("a", 0, GB, 1)], [], [], NOW)

    assert diet.enough_data is False
    assert diet.message == "not enough data"
    assert diet.samples == 2
    assert diet.db_bytes_at_horizon is None


def test_forecast_message_band_and_restore() -> None:
    db = [_db("a", d, GB + (14 - d) * GB // 14, 10 * (14 - d)) for d in (14, 7, 0)]
    dumps = [_dump(d, GB // 2 + (14 - d) * GB // 28, 120) for d in (14, 7, 0)]
    diet = build_data_diet(db, [], dumps, NOW)

    assert diet.enough_data
    assert diet.db_bytes == 2 * GB
    assert diet.horizon_month == "March 2027"
    # +1 GB per 14 days, 90 days ahead
    assert abs((diet.db_bytes_at_horizon or 0) - (2 * GB + 90 * GB / 14)) < GB / 100
    assert diet.band_low == diet.band_high == diet.db_bytes_at_horizon  # perfect line, zero band
    assert "backup grows to" in diet.message and "by March 2027" in diet.message
    assert diet.restore_minutes_now == 4.0  # 120 s dump x 2
    assert (diet.restore_minutes_at_horizon or 0) > 4.0
    assert (diet.days_to_restore_alert or 0) > 0


def test_noisy_series_gets_a_wider_band() -> None:
    db = [_db("a", d, v, 1) for d, v in ((6, 100), (4, 300), (2, 200), (0, 400))]
    diet = build_data_diet(db, [], [], NOW)

    assert (diet.band_low or 0) < (diet.db_bytes_at_horizon or 0) < (diet.band_high or 0)


def test_shrinking_database_does_not_forecast_below_now() -> None:
    db = [_db("a", d, 1000 - 10 * (7 - d), 1) for d in (7, 3, 0)]
    diet = build_data_diet(db, [], [], NOW)

    assert diet.db_bytes_at_horizon == diet.db_bytes


def test_top_three_high_frequency_by_growth() -> None:
    days = (6, 3, 0)
    db: list[Record] = []
    for d in days:
        g = 6 - d
        db += [
            _db("fast_big", d, 1000 + 5000 * g, 100 * g),
            _db("fast_mid", d, 1000 + 3000 * g, 100 * g),
            _db("fast_small", d, 1000 + 100 * g, 100 * g),
            _db("slow_huge", d, 1000 + 90000 * g, 0),  # no row growth: not high frequency
            _db("records", d, 1000 + 99999 * g, 1000 * g),  # broken down per source instead
            _db("shrinking", d, 9000 - 100 * g, 100 * g),
        ]
    src = [_src("network", d, 4000 * (6 - d), 200 * (6 - d)) for d in days]
    diet = build_data_diet(db, src, [], NOW)

    assert [(h.kind, h.name) for h in diet.heaviest] == [
        ("table", "fast_big"),
        ("source", "network"),
        ("table", "fast_mid"),
    ]
    assert diet.heaviest[0].bytes_per_day > diet.heaviest[1].bytes_per_day / 1
