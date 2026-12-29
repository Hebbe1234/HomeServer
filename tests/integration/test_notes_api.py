import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import run_source
from homeserver.sources.obsidian.source import ObsidianSource
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
FIXTURE = Path(__file__).parent.parent / "fixtures" / "obsidian_vault"
FOLDERS = ["Dagbog", "Projekter"]


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    target = tmp_path / "vault"
    shutil.copytree(FIXTURE, target)
    return target


@pytest.fixture
def app(database_url: str, session: Session, vault: Path) -> Iterator[FastAPI]:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        obsidian_dir=str(vault),
        obsidian_folders=",".join(FOLDERS),
    )
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


@pytest.fixture
async def indexed(session: Session, vault: Path) -> None:
    source = ObsidianSource(vault, FOLDERS, [], 30, 180, ZoneInfo("UTC"))
    assert await run_source(source, Repository(session), FixedClock(NOW))


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


@pytest.mark.usefixtures("indexed")
async def test_list_has_no_text_and_never_private_notes(app: FastAPI) -> None:
    r = await get(app, "/notes")
    assert r.status_code == 200
    items = r.json()
    paths = [n["path"] for n in items]
    assert "Dagbog/2026-12-01.md" in paths
    assert not any("Tag-privat" in p or "Frontmatter-privat" in p or "Hemmelig" in p for p in paths)
    assert all(set(n) == {"path", "title", "tags", "mtime"} for n in items)
    mtimes = [n["mtime"] for n in items]
    assert mtimes == sorted(mtimes, reverse=True)


@pytest.mark.usefixtures("indexed")
async def test_list_filters_by_folder_tag_and_limit(app: FastAPI) -> None:
    folder = (await get(app, "/notes?folder=Dagbog")).json()
    assert [n["path"] for n in folder] == ["Dagbog/2026-12-01.md"]
    tagged = (await get(app, "/notes?tag=udendørs")).json()
    assert [n["path"] for n in tagged] == ["Dagbog/2026-12-01.md"]
    assert (await get(app, "/notes?tag=findes-ikke")).json() == []
    assert len((await get(app, "/notes?limit=1")).json()) == 1
    assert (await get(app, "/notes?limit=0")).status_code == 422


@pytest.mark.usefixtures("indexed")
async def test_tags_with_counts(app: FastAPI) -> None:
    r = await get(app, "/notes/tags")
    assert r.status_code == 200
    tags = {t["tag"]: t["count"] for t in r.json()}
    assert tags["dagbog"] == 1
    assert "private" not in tags


@pytest.mark.usefixtures("indexed")
async def test_one_note_has_text_links_and_backlinks(app: FastAPI) -> None:
    r = await get(app, "/notes/Dagbog/2026-12-01.md")
    assert r.status_code == 200
    body = r.json()
    assert body["title"] == "Søndagstur på Ærø"
    assert "Gik en lang tur." in body["text"]
    links = {link["target"]: link["path"] for link in body["links"]}
    assert links["Projekter/Hjemmeserver"] == "Projekter/Hjemmeserver.md"
    assert links["Indkøb"] == "Projekter/Indkøb.md"
    assert body["backlinks"] == [{"path": "Projekter/Indkøb.md", "title": "Indkøb"}]


@pytest.mark.usefixtures("indexed")
async def test_unresolved_link_has_null_path(app: FastAPI, vault: Path, session: Session) -> None:
    (vault / "Projekter" / "Ny.md").write_text("# Ny\n\n[[Findes ikke]]\n", encoding="utf-8")
    source = ObsidianSource(vault, FOLDERS, [], 30, 180, ZoneInfo("UTC"))
    assert await run_source(source, Repository(session), FixedClock(NOW))
    body = (await get(app, "/notes/Projekter/Ny.md")).json()
    assert body["links"] == [{"target": "Findes ikke", "path": None}]


@pytest.mark.usefixtures("indexed")
@pytest.mark.parametrize(
    "path",
    [
        "Projekter/Tag-privat.md",
        "Projekter/Frontmatter-privat.md",
        "Privat/Hemmelig.md",
        "Findes/ikke.md",
        "../etc/passwd",
        "Andet/uden-for.md",
    ],
)
async def test_unknown_or_private_path_is_404(app: FastAPI, path: str) -> None:
    assert (await get(app, f"/notes/{path}")).status_code == 404


@pytest.mark.usefixtures("indexed")
async def test_note_turned_private_since_the_scan_is_404(app: FastAPI, vault: Path) -> None:
    (vault / "Projekter" / "Indkøb.md").write_text("---\nprivate: true\n---\nhemmeligt\n")
    assert (await get(app, "/notes/Projekter/Indkøb.md")).status_code == 404
    # a backlink from a note that has turned private is dropped too
    assert (await get(app, "/notes/Dagbog/2026-12-01.md")).json()["backlinks"] == []


async def test_without_a_vault_the_note_is_404(session: Session, database_url: str) -> None:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    try:
        assert (await get(app, "/notes/Dagbog/2026-12-01.md")).status_code == 404
        assert (await get(app, "/notes")).json() == []
    finally:
        app.state.engine.dispose()


@pytest.mark.usefixtures("indexed")
async def test_search_hits_point_at_the_notes_page(session: Session) -> None:
    from homeserver.search.query import search

    groups = search(session, "Søndagstur", "notes", 5)["groups"]
    assert groups and groups[0]["results"][0]["page"] == "notes"
