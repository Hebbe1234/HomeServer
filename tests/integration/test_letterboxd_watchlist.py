from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.orm import Session

from homeserver.queries import get_watchlist
from homeserver.sources.letterboxd import import_csv as import_csv_module
from homeserver.sources.letterboxd.import_csv import import_watchlist, main
from homeserver.store.repo import Repository

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "letterboxd" / "watchlist.csv"
TZ = ZoneInfo("Europe/Copenhagen")


def test_import_stores_watchlist(session: Session) -> None:
    repo = Repository(session)
    result = import_watchlist(FIXTURE, repo, TZ)

    assert (result.imported, result.skipped) == (3, 0)
    items = get_watchlist(repo, TZ)
    assert [i.title for i in items] == ["Anora", "Stalker", "Perfect Blue"]  # newest added first
    assert items[2].added == date(2026, 10, 1)
    assert items[2].link == "https://boxd.it/w001"


def test_reimport_is_idempotent(session: Session) -> None:
    repo = Repository(session)
    import_watchlist(FIXTURE, repo, TZ)
    before = get_watchlist(repo, TZ)
    import_watchlist(FIXTURE, repo, TZ)

    assert get_watchlist(repo, TZ) == before
    assert len(repo.list_records("letterboxd", "film_watchlist")) == 3


def test_film_dropped_from_csv_disappears(session: Session, tmp_path: Path) -> None:
    repo = Repository(session)
    import_watchlist(FIXTURE, repo, TZ)
    shorter = tmp_path / "w.csv"
    lines = FIXTURE.read_text(encoding="utf-8").splitlines()
    shorter.write_text("\n".join(x for x in lines if "Stalker" not in x) + "\n", encoding="utf-8")

    import_watchlist(shorter, repo, TZ)

    assert [i.title for i in get_watchlist(repo, TZ)] == ["Anora", "Perfect Blue"]


def test_watchlist_leaves_diary_records_alone(session: Session, tmp_path: Path) -> None:
    from homeserver.sources.letterboxd.import_csv import import_csv

    repo = Repository(session)
    diary = Path(str(FIXTURE).replace("watchlist.csv", "diary.csv"))
    import_csv(diary, repo, TZ)
    import_watchlist(FIXTURE, repo, TZ)
    empty = tmp_path / "e.csv"
    empty.write_text("Date,Name,Year,Letterboxd URI\n", encoding="utf-8")
    import_watchlist(empty, repo, TZ)

    assert get_watchlist(repo, TZ) == []
    assert len(repo.list_records("letterboxd", "film_watch")) == 3


def test_cli_imports_watchlist_twice(
    session: Session, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class FakeEngine:
        def dispose(self) -> None:
            pass

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    monkeypatch.setenv("HOMESERVER_DATABASE_URL", "postgresql://unused/unused")
    monkeypatch.setenv("HOMESERVER_HOME_LAT", "57.0")
    monkeypatch.setenv("HOMESERVER_HOME_LON", "9.9")
    monkeypatch.setattr(import_csv_module, "make_engine", lambda _url: FakeEngine())
    monkeypatch.setattr(import_csv_module, "make_open_repo", lambda _engine: open_repo)

    assert main(["--watchlist", str(FIXTURE)]) == 0
    assert main(["--watchlist", str(FIXTURE)]) == 0
    assert capsys.readouterr().out.count("imported 3, skipped 0") == 2
    assert len(Repository(session).list_records("letterboxd", "film_watchlist")) == 3
