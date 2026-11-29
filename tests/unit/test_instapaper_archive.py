from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from homeserver.sources.instapaper.archive import (
    BLOCKED,
    FAILED,
    GONE,
    SAVED,
    archive_bookmark,
    new_client,
)

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
ARTICLE = (
    "<html><head><title>Hello</title></head><body><nav>menu</nav><article>"
    + "<p>The quick brown fox jumps over the lazy dog. </p>" * 30
    + "</article></body></html>"
)


def names(path: Path) -> list[str]:
    return sorted(p.name for p in path.iterdir())


async def run(
    tmp_path: Path, handler: httpx.MockTransport | None, bookmark_id: int = 42, **kw: object
):  # type: ignore[no-untyped-def]
    async with new_client(handler) as client:
        return await archive_bookmark(
            client, bookmark_id, "https://example.com/a", tmp_path, now=lambda: NOW, **kw
        )  # type: ignore[arg-type]


def html_response(body: str = ARTICLE, ctype: str = "text/html; charset=utf-8") -> httpx.Response:
    return httpx.Response(200, content=body.encode(), headers={"content-type": ctype})


async def test_saved_writes_html_and_text(tmp_path: Path) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return html_response()

    r = await run(tmp_path, httpx.MockTransport(handler))
    assert r.status == SAVED
    assert r.error is None and r.fetched_at == NOW
    assert (tmp_path / "42.html").read_text() == ARTICLE
    assert "quick brown fox" in (tmp_path / "42.txt").read_text()
    assert "menu" not in (tmp_path / "42.txt").read_text()
    assert r.path == str(tmp_path / "42.html")
    assert r.bytes == len(ARTICLE.encode())
    assert "HomeServer" in seen[0].headers["user-agent"]


@pytest.mark.parametrize(
    ("code", "status"),
    [(404, GONE), (410, GONE), (401, BLOCKED), (403, BLOCKED), (500, FAILED), (429, FAILED)],
)
async def test_http_errors(tmp_path: Path, code: int, status: str) -> None:
    r = await run(tmp_path, httpx.MockTransport(lambda _: httpx.Response(code)))
    assert r.status == status
    assert r.error
    assert not names(tmp_path)


async def test_paywall_marker_is_blocked(tmp_path: Path) -> None:
    page = "<html><body><p>Please subscribe to continue reading. Sign in to read.</p></body></html>"
    r = await run(tmp_path, httpx.MockTransport(lambda _: html_response(page)))
    assert r.status == BLOCKED


async def test_oversized_is_failed(tmp_path: Path) -> None:
    r = await run(tmp_path, httpx.MockTransport(lambda _: html_response()), max_bytes=100)
    assert r.status == FAILED and "large" in (r.error or "")
    assert not names(tmp_path)


async def test_non_html_is_failed(tmp_path: Path) -> None:
    r = await run(tmp_path, httpx.MockTransport(lambda _: html_response("%PDF", "application/pdf")))
    assert r.status == FAILED and "content-type" in (r.error or "")


async def test_network_error_never_raises(tmp_path: Path) -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("nope")

    r = await run(tmp_path, httpx.MockTransport(boom))
    assert r.status == FAILED


async def test_bad_scheme_is_failed(tmp_path: Path) -> None:
    async with new_client(httpx.MockTransport(lambda _: html_response())) as c:
        r = await archive_bookmark(c, 1, "file:///etc/passwd", tmp_path)
    assert r.status == FAILED


async def test_creates_missing_dir_and_ids_only(tmp_path: Path) -> None:
    target = tmp_path / "sub" / "dir"
    r = await run(target, httpx.MockTransport(lambda _: html_response()), bookmark_id=7)
    assert r.status == SAVED
    assert names(target) == ["7.html", "7.txt"]


async def test_non_integer_id_rejected(tmp_path: Path) -> None:
    r = await run(
        tmp_path,
        httpx.MockTransport(lambda _: html_response()),
        bookmark_id="../x",  # type: ignore[arg-type]
    )
    assert r.status == FAILED
    assert not names(tmp_path)
