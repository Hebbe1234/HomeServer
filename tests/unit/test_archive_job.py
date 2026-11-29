from datetime import UTC, datetime, timedelta
from pathlib import Path

from homeserver.sources.instapaper.archive import FAILED, GONE, SAVED, ArchiveResult
from homeserver.sources.instapaper.archive_job import (
    Candidate,
    dir_size,
    run_archive_job,
)

T0 = datetime(2026, 11, 29, 2, 0, tzinfo=UTC)


class Harness:
    def __init__(self, candidates: list[Candidate]) -> None:
        self.candidates = candidates
        self.stored: dict[int, tuple[str, str | None]] = {}
        self.fetched: list[int] = []
        self.sleeps: list[float] = []
        self.free = 10**12
        self.size = 0
        self.results: dict[int, ArchiveResult] = {}
        self.summaries: list[dict] = []

    async def fetch(self, bookmark_id: int, url: str) -> ArchiveResult:
        self.fetched.append(bookmark_id)
        self.size += 100
        return self.results.get(
            bookmark_id, ArchiveResult(SAVED, f"/d/{bookmark_id}.html", 100, T0)
        )

    def store(self, bookmark_id: int, url: str, r: ArchiveResult) -> None:
        self.stored[bookmark_id] = (r.status, r.path)

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)

    async def run(self, **kw) -> dict:
        args = {
            "candidates": lambda: [
                Candidate(
                    c.bookmark_id,
                    c.url,
                    c.gone,
                    c.saved_at,
                    self.stored.get(c.bookmark_id, (None, None))[0],
                )
                for c in self.candidates
            ],
            "fetch": self.fetch,
            "store": self.store,
            "rescue": lambda bid, url: self.stored.__setitem__(bid, (GONE, self.stored[bid][1])),
            "free_bytes": lambda: self.free,
            "archive_bytes": lambda: self.size,
            "sleep": self.sleep,
            "now": lambda: T0,
            "rate_per_minute": 5,
            "run_cap": 100,
            "min_free_bytes": 1000,
            "max_archive_bytes": 10**9,
        }
        args.update(kw)
        summary = await run_archive_job(**args)
        self.summaries.append(summary)
        return summary


def cand(i: int, day: int = 1, gone: bool = False, url: str | None = "https://x/") -> Candidate:
    return Candidate(i, url, gone, T0 - timedelta(days=day), None)


async def test_newest_saves_first_and_rate_limited() -> None:
    h = Harness([cand(1, day=10), cand(2, day=1), cand(3, day=5)])
    s = await h.run()
    assert h.fetched == [2, 3, 1]
    assert h.sleeps == [12.0, 12.0]  # 5 per minute, none before the first
    assert s["saved"] == 3 and s["stopped"] is None


async def test_second_run_does_nothing_new() -> None:
    h = Harness([cand(1), cand(2)])
    await h.run()
    h.fetched.clear()
    s = await h.run()
    assert h.fetched == [] and s["attempted"] == 0


async def test_run_cap() -> None:
    h = Harness([cand(i, day=i) for i in range(1, 6)])
    s = await h.run(run_cap=2)
    assert h.fetched == [1, 2]
    assert s["stopped"] == "run_cap" and s["remaining"] == 3


async def test_disk_guard_stops_cleanly() -> None:
    h = Harness([cand(1), cand(2)])
    h.free = 10
    s = await h.run()
    assert h.fetched == [] and s["stopped"] == "disk_low"


async def test_size_cap_stops_midway() -> None:
    h = Harness([cand(i, day=i) for i in range(1, 6)])
    s = await h.run(max_archive_bytes=250)
    assert h.fetched == [1, 2, 3]
    assert s["stopped"] == "size_cap"


async def test_gone_bookmark_with_copy_is_rescued_without_fetch() -> None:
    h = Harness([cand(1, gone=True), cand(2, gone=True)])
    h.stored[1] = (SAVED, "/d/1.html")
    s = await h.run()
    assert h.stored[1] == (GONE, "/d/1.html")
    assert 2 not in h.stored and h.fetched == []
    assert s["rescued"] == 1
    s = await h.run()
    assert s["rescued"] == 0


async def test_failed_result_is_stored_and_not_retried_same_night() -> None:
    h = Harness([cand(1)])
    h.results[1] = ArchiveResult(FAILED, error="HTTP 500")
    s = await h.run()
    assert h.stored[1][0] == FAILED and s["failed"] == 1
    h.fetched.clear()
    await h.run()
    assert h.fetched == []


async def test_missing_url_is_marked_failed() -> None:
    h = Harness([cand(1, url=None)])
    await h.run()
    assert h.stored[1][0] == FAILED and h.fetched == []


def test_dir_size(tmp_path: Path) -> None:
    (tmp_path / "a.html").write_bytes(b"x" * 10)
    (tmp_path / "a.txt").write_bytes(b"y" * 5)
    assert dir_size(tmp_path) == 15
    assert dir_size(tmp_path / "missing") == 0
