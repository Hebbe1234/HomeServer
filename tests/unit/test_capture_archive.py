from contextlib import contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx

from homeserver.capture_archive import make_capture_archiver
from homeserver.core.config import Settings
from tests.helpers import FixedClock


class FakeRepo:
    def __init__(self) -> None:
        self.calls: list[tuple[int, str, str | None, str | None]] = []
        self.session = SimpleNamespace(commit=lambda: None)

    def set_capture_archive(self, cid: int, status: str, path: str | None, error: str | None):
        self.calls.append((cid, status, path, error))


def _archiver(tmp_path, repo, monkeypatch, handler):
    import homeserver.capture_archive as mod

    monkeypatch.setattr(
        mod, "new_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )

    @contextmanager
    def open_repo():
        yield repo

    settings = Settings(
        database_url="postgresql://x/y", archive_dir=str(tmp_path), home_lat=1.0, home_lon=1.0
    )  # type: ignore[arg-type]
    return make_capture_archiver(settings, open_repo, FixedClock(datetime(2026, 12, 3, tzinfo=UTC)))


async def test_failure_is_recorded_once_without_retry(tmp_path, monkeypatch) -> None:
    hits = []

    def handler(request: httpx.Request) -> httpx.Response:
        hits.append(1)
        return httpx.Response(500)

    repo = FakeRepo()
    await _archiver(tmp_path, repo, monkeypatch, handler)(7, "https://example.com/x")
    assert hits == [1]
    assert repo.calls == [(7, "failed", None, "HTTP 500")]


async def test_success_is_stored_under_captures(tmp_path, monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="<html><body><p>hello</p></body></html>",
        )

    repo = FakeRepo()
    await _archiver(tmp_path, repo, monkeypatch, handler)(8, "https://example.com/x")
    cid, status, path, _ = repo.calls[0]
    assert (cid, status) == (8, "saved")
    assert path is not None and "/captures/8" in path
