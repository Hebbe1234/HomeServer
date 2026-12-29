import shutil
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from homeserver.search.query import search
from homeserver.sources.base import run_source
from homeserver.sources.obsidian.source import ObsidianSource
from homeserver.store.models import NoteRow, SearchIndexRow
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


def make(vault: Path, folders: list[str] | None = None) -> ObsidianSource:
    return ObsidianSource(
        vault, FOLDERS if folders is None else folders, [], 30, 180, ZoneInfo("UTC")
    )


def notes(session: Session) -> dict[str, NoteRow]:
    return {n.path: n for n in session.scalars(select(NoteRow))}


def indexed(session: Session) -> set[str]:
    return set(session.scalars(select(SearchIndexRow.ref).where(SearchIndexRow.source == "notes")))


def index_row_ids(session: Session) -> set[int]:
    return set(session.scalars(select(SearchIndexRow.id).where(SearchIndexRow.source == "notes")))


def hits(session: Session, q: str) -> list[str]:
    result = search(session, q, "notes", 20)
    return [r["ref"] for g in result["groups"] for r in g["results"]]


async def test_first_run_indexes_fixture_and_second_run_writes_nothing(
    session: Session, vault: Path
) -> None:
    repo = Repository(session)
    source = make(vault)
    assert await run_source(source, repo, FixedClock(NOW))
    stored = notes(session)
    assert "Dagbog/2026-12-01.md" in stored
    assert stored["Dagbog/2026-12-01.md"].title == "Søndagstur på Ærø"
    assert "udendørs" in stored["Dagbog/2026-12-01.md"].tags
    assert stored["Dagbog/2026-12-01.md"].links == ["Projekter/Hjemmeserver", "Indkøb"]
    assert indexed(session) == set(stored)
    assert not {"Projekter/Frontmatter-privat.md", "Projekter/Tag-privat.md"} & set(stored)
    rec = repo.latest_record("obsidian", "vault_scan")
    assert rec is not None
    assert rec.payload["added"] == len(stored) and rec.payload["changed"] == 0
    assert "text" not in rec.payload and "Gik en lang tur" not in str(rec.payload)

    before = {p: (n.id, n.indexed_at) for p, n in stored.items()}
    index_ids = set(index_row_ids(session))
    later = FixedClock(datetime(2026, 12, 29, 13, 0, tzinfo=UTC))
    assert await run_source(source, repo, later)
    assert {p: (n.id, n.indexed_at) for p, n in notes(session).items()} == before
    assert index_ids == set(index_row_ids(session))
    rec = repo.latest_record("obsidian", "vault_scan")
    assert rec is not None
    assert (rec.payload["added"], rec.payload["changed"], rec.payload["removed"]) == (0, 0, 0)
    assert rec.payload["unchanged"] == len(stored)


async def test_search_finds_a_word_from_a_note(session: Session, vault: Path) -> None:
    repo = Repository(session)
    await run_source(make(vault), repo, FixedClock(NOW))
    assert hits(session, "blåbær") == ["Projekter/Hjemmeserver.md"]
    assert hits(session, "blabaer") == ["Projekter/Hjemmeserver.md"]
    assert hits(session, "Skal aldrig indekseres") == []  # Privat/ is outside the allow-list


async def test_edit_add_delete_and_newly_private_are_reflected(
    session: Session, vault: Path
) -> None:
    repo = Repository(session)
    source = make(vault)
    await run_source(source, repo, FixedClock(NOW))
    old_sha = notes(session)["Projekter/Indkøb.md"].sha
    old_indexed = {p: n.indexed_at for p, n in notes(session).items()}

    (vault / "Projekter" / "Indkøb.md").write_text("# Indkøb\nNu med rødgrød.\n")
    (vault / "Projekter" / "Ny.md").write_text("# Ny note\nUnikt ord: kardemomme.\n")
    (vault / "Projekter" / "Ødelagt-yaml.md").unlink()
    (vault / "Projekter" / "Hjemmeserver.md").write_text("# Hjemmeserver\nhemmeligt #private\n")
    later = FixedClock(datetime(2026, 12, 29, 13, 0, tzinfo=UTC))
    await run_source(source, repo, later)

    stored = notes(session)
    assert stored["Projekter/Indkøb.md"].sha != old_sha
    assert stored["Projekter/Indkøb.md"].indexed_at > old_indexed["Projekter/Indkøb.md"]
    assert stored["Dagbog/2026-12-01.md"].indexed_at == old_indexed["Dagbog/2026-12-01.md"]
    assert "Projekter/Ny.md" in stored
    assert "Projekter/Ødelagt-yaml.md" not in stored
    assert "Projekter/Hjemmeserver.md" not in stored
    assert indexed(session) == set(stored)
    assert hits(session, "rødgrød") == ["Projekter/Indkøb.md"]
    assert hits(session, "kardemomme") == ["Projekter/Ny.md"]
    assert hits(session, "blåbær") == []  # the note turned private: gone from the index
    assert hits(session, "hemmeligt") == []
    rec = repo.latest_record("obsidian", "vault_scan")
    assert rec is not None
    assert (rec.payload["added"], rec.payload["changed"], rec.payload["removed"]) == (1, 1, 2)


async def test_unset_or_missing_directory_is_idle_not_failing(
    session: Session, tmp_path: Path, vault: Path
) -> None:
    repo = Repository(session)
    missing = ObsidianSource(tmp_path / "nej", [], [], 30, 180, ZoneInfo("UTC"))
    assert await run_source(missing, repo, FixedClock(NOW))
    assert notes(session) == {}
    status = repo.get_status("obsidian")
    assert status is not None and status.last_error is None

    # a vault that disappears later keeps what was indexed
    source = make(vault)
    await run_source(source, repo, FixedClock(NOW))
    count = len(notes(session))
    shutil.rmtree(vault)
    assert await run_source(source, repo, FixedClock(NOW))
    assert len(notes(session)) == count == len(indexed(session))
