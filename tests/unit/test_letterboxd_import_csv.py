from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from homeserver.sources.letterboxd.import_csv import (
    CsvFormatError,
    main,
    parse_diary_csv,
    parse_watchlist_csv,
    to_record,
    watchlist_record,
)
from homeserver.sources.letterboxd.keys import watch_key, watchlist_key

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "letterboxd"
TZ = ZoneInfo("Europe/Copenhagen")
HEADER = "Date,Name,Year,Letterboxd URI,Rating\n"


def test_parses_reduced_columns_and_falls_back_to_date() -> None:
    result = parse_diary_csv((FIXTURES / "diary.csv").read_text(encoding="utf-8"))

    assert result.skipped == 0
    heat, klara, focker = result.entries
    assert (heat.title, heat.year, heat.rating, heat.rewatch) == ("Heat", 1995, 4.5, False)
    assert heat.watched_date == date(2026, 9, 1)
    assert heat.uri == "https://boxd.it/aaa1"
    assert klara.rating is None
    assert focker.rating == 1.5


def test_full_export_uses_watched_date_rewatch_and_tags() -> None:
    result = parse_diary_csv((FIXTURES / "diary_full.csv").read_text(encoding="utf-8"))

    [entry] = result.entries
    assert entry.watched_date == date(2026, 11, 22)  # not the 2026-11-24 rating date
    assert entry.rewatch is True
    assert entry.tags == ["drama", "favourite"]
    assert entry.rating == 4.0


def test_malformed_rows_are_skipped_and_counted() -> None:
    text = HEADER + (
        "2026-09-01,Good,2000,https://boxd.it/a,3\n"
        "not-a-date,BadDate,2000,https://boxd.it/b,3\n"
        "2026-09-01,,2000,https://boxd.it/c,3\n"
        "2026-09-01,BadYear,20x0,https://boxd.it/d,3\n"
        "2026-09-01,BadRating,2000,https://boxd.it/e,9\n"
        "2026-09-01,Short\n"
    )
    result = parse_diary_csv(text)

    assert [e.title for e in result.entries] == ["Good"]
    assert result.skipped == 5


def test_missing_required_column_is_a_format_error() -> None:
    with pytest.raises(CsvFormatError):
        parse_diary_csv("Date,Name,Year\n2026-09-01,Heat,1995\n")
    with pytest.raises(CsvFormatError):
        parse_diary_csv("")


def test_record_matches_rss_key_so_a_later_rss_fetch_upserts_the_same_row() -> None:
    [heat, *_] = parse_diary_csv((FIXTURES / "diary.csv").read_text(encoding="utf-8")).entries
    record = to_record(heat, TZ)

    assert record.external_id == watch_key("HEAT ", 1995, date(2026, 9, 1))
    assert (record.source, record.kind) == ("letterboxd", "film_watch")
    assert record.observed_at == datetime(2026, 9, 1, 10, 0, tzinfo=UTC)
    assert record.payload["rating"] == 4.5
    assert record.payload["link"] == "https://boxd.it/aaa1"


def test_cli_exits_nonzero_on_malformed_file(tmp_path: Path) -> None:
    bad = tmp_path / "bad.csv"
    bad.write_text("foo,bar\n1,2\n", encoding="utf-8")
    assert main([str(bad)]) == 1
    assert main([str(tmp_path / "missing.csv")]) == 1


WL_HEADER = "Date,Name,Year,Letterboxd URI\n"


def test_parses_watchlist_csv() -> None:
    result = parse_watchlist_csv((FIXTURES / "watchlist.csv").read_text(encoding="utf-8"))

    assert result.skipped == 0
    blue, stalker, anora = result.entries
    assert (blue.title, blue.year, blue.added) == ("Perfect Blue", 1997, date(2026, 10, 1))
    assert blue.uri == "https://boxd.it/w001"
    assert (stalker.title, anora.year) == ("Stalker", 2024)


def test_watchlist_malformed_rows_are_skipped_and_counted() -> None:
    text = WL_HEADER + (
        "2026-09-01,Good,2000,https://boxd.it/a\n"
        "not-a-date,BadDate,2000,https://boxd.it/b\n"
        "2026-09-01,,2000,https://boxd.it/c\n"
        "2026-09-01,BadYear,20x0,https://boxd.it/d\n"
        "2026-09-01,Short\n"
    )
    result = parse_watchlist_csv(text)

    assert [e.title for e in result.entries] == ["Good"]
    assert result.skipped == 4


def test_watchlist_missing_column_is_a_format_error() -> None:
    with pytest.raises(CsvFormatError):
        parse_watchlist_csv("Date,Name\n2026-09-01,Heat\n")


def test_watchlist_record_shape() -> None:
    [blue, *_] = parse_watchlist_csv((FIXTURES / "watchlist.csv").read_text("utf-8")).entries
    record = watchlist_record(blue, TZ)

    assert (record.source, record.kind) == ("letterboxd", "film_watchlist")
    assert record.external_id == watchlist_key(" PERFECT  blue", 1997)
    assert record.observed_at == datetime(2026, 10, 1, 10, 0, tzinfo=UTC)
    assert record.payload == {"title": "Perfect Blue", "year": 1997, "link": "https://boxd.it/w001"}


def test_cli_watchlist_exits_nonzero_on_malformed_file(tmp_path: Path) -> None:
    bad = tmp_path / "bad.csv"
    bad.write_text("foo,bar\n1,2\n", encoding="utf-8")
    assert main(["--watchlist", str(bad)]) == 1
