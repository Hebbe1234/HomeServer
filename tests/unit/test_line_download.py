from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import respx

from homeserver.core.config import Settings
from homeserver.line_quality import assess, download_finding
from homeserver.sources.base import Record
from homeserver.sources.line.download import (
    DownloadResult,
    download_record,
    make_line_download_job,
    measure_download,
)
from tests.helpers import FixedClock

URL = "https://files.example.com/10mb.bin"
NOW = datetime(2026, 12, 10, 2, 30, 5, tzinfo=UTC)  # 03:30 in Copenhagen


class Ticks:
    """A fake clock: 0.0 at the first call, then `step` seconds later."""

    def __init__(self, step: float) -> None:
        self._values = [0.0, step]

    def __call__(self) -> float:
        return self._values.pop(0)


@respx.mock
async def test_download_reports_seconds_and_mbit_per_s() -> None:
    respx.get(URL).respond(200, content=b"x" * 5_000_000)
    result = await measure_download(URL, monotonic=Ticks(2.0))
    assert result == DownloadResult(True, 2.0, 5_000_000, 20.0)  # 40 Mbit in 2 s


@respx.mock
async def test_http_error_and_network_error_are_failures() -> None:
    respx.get(URL).respond(404)
    assert (await measure_download(URL)).ok is False
    respx.get(URL).mock(side_effect=httpx.ConnectError("down"))
    assert (await measure_download(URL)).ok is False


@respx.mock
async def test_empty_body_is_a_failure() -> None:
    respx.get(URL).respond(200, content=b"")
    assert (await measure_download(URL)).ok is False


def test_record_is_one_per_local_day() -> None:
    record = download_record(
        DownloadResult(True, 2.0, 5_000_000, 20.0), FixedClock(NOW), "Europe/Copenhagen"
    )
    assert (record.source, record.kind, record.external_id) == ("line", "download", "2026-12-10")
    assert record.payload["mbit_per_s"] == 20.0


class FakeRepo:
    def __init__(self) -> None:
        self.saved: list[Record] = []
        self.session = self

    def upsert_record(self, record: Record) -> None:
        self.saved.append(record)

    def commit(self) -> None:
        pass


def _job(url: str | None, repo: FakeRepo) -> Any:
    from contextlib import contextmanager

    @contextmanager
    def open_repo():  # type: ignore[no-untyped-def]
        yield repo

    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        line_download_url=url,
    )
    return make_line_download_job(settings, open_repo, FixedClock(NOW))


@respx.mock
async def test_no_download_when_the_url_is_unset() -> None:
    route = respx.get(URL).respond(200, content=b"x")
    repo = FakeRepo()
    await _job(None, repo)()
    assert route.call_count == 0 and repo.saved == []


@respx.mock
async def test_one_record_when_the_url_is_set() -> None:
    respx.get(URL).respond(200, content=b"x" * 1000)
    repo = FakeRepo()
    await _job(URL, repo)()
    assert len(repo.saved) == 1 and repo.saved[0].kind == "download"
    assert repo.saved[0].payload["ok"] is True


def _nights(speeds: list[float | None]) -> list[Record]:
    return [
        Record(
            "line",
            "download",
            f"2026-12-0{i + 1}",
            {"ok": s is not None, "mbit_per_s": s, "seconds": 3.0, "bytes": 1},
            NOW,
        )
        for i, s in enumerate(speeds)
    ]


def test_slow_downloads_are_a_finding_against_the_paid_speed() -> None:
    text = download_finding(_nights([200.0, 250.0, 300.0, None]), 500.0)
    assert text == "downloads ran at 250 of 500 Mbit/s paid (median of 3 nights)"


def test_download_finding_needs_paid_speed_enough_nights_and_a_real_shortfall() -> None:
    assert download_finding(_nights([100.0] * 5), None) is None
    assert download_finding(_nights([100.0, 100.0]), 500.0) is None
    assert download_finding(_nights([400.0] * 5), 500.0) is None


def test_the_finding_is_part_of_the_verdict() -> None:
    found = assess([], [], ZoneInfo("Europe/Copenhagen"), _nights([100.0] * 4), 500.0)
    assert found.verdict == "downloads ran at 100 of 500 Mbit/s paid (median of 4 nights)"
