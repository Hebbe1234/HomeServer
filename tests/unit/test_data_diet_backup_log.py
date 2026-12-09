from datetime import UTC, datetime
from pathlib import Path

from homeserver.sources.data_diet.backup_log import (
    LOG_NAME,
    BackupSample,
    parse_line,
    parse_log,
    read_backup_log,
)

T = datetime(2026, 12, 9, 3, 30, 5, tzinfo=UTC)


def test_parses_a_full_line() -> None:
    line = "2026-12-09T03:30:05Z dump_bytes=1234 seconds=17 archive_bytes=99"
    assert parse_line(line) == BackupSample(T, 1234, 17, 99)


def test_archive_is_optional() -> None:
    assert parse_line("2026-12-09T03:30:05Z dump_bytes=5 seconds=0") == BackupSample(T, 5, 0, None)


def test_bad_lines_are_skipped_and_result_is_sorted() -> None:
    text = (
        "2026-12-10T03:30:05Z dump_bytes=2 seconds=1\n"
        "garbage\n"
        "\n"
        "2026-12-09T03:30:05Z dump_bytes=x seconds=1\n"
        "2026-12-09T03:30:05Z dump_bytes=1 seconds=1\n"
        "not-a-time dump_bytes=1 seconds=1\n"
        "2026-12-09T03:30:05Z seconds=1\n"
    )
    assert [s.dump_bytes for s in parse_log(text)] == [1, 2]


def test_missing_file_or_unset_dir_is_not_an_error(tmp_path: Path) -> None:
    assert read_backup_log(None) == []
    assert read_backup_log(str(tmp_path / "nope")) == []
    assert read_backup_log(str(tmp_path)) == []


def test_reads_the_log_file(tmp_path: Path) -> None:
    (tmp_path / LOG_NAME).write_text("2026-12-09T03:30:05Z dump_bytes=7 seconds=3\n")
    assert read_backup_log(str(tmp_path)) == [BackupSample(T, 7, 3, None)]
