from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect, text
from sqlalchemy.orm import Session

from homeserver.search.indexer import reindex
from homeserver.sources.base import Record
from homeserver.store.repo import Repository, SearchDoc
from tests.helpers import T0
from tests.integration.conftest import REPO_ROOT

CPH = ZoneInfo("Europe/Copenhagen")


@pytest.fixture
def repo(session: Session) -> Repository:
    return Repository(session)


def _match(session: Session, query: str) -> set[str]:
    rows = session.execute(
        text(
            "SELECT title FROM search_index "
            "WHERE tsv @@ plainto_tsquery('danish', immutable_unaccent(:q))"
        ),
        {"q": query},
    )
    return {r[0] for r in rows}


def _snapshot(repo: Repository, at: datetime, tasks: list[dict[str, object]]) -> None:
    repo.upsert_record(Record("todoist", "task_snapshot", at.isoformat(), {"tasks": tasks}, at))


def _task(task_id: str, content: str, due: str | None = None) -> dict[str, object]:
    return {
        "id": task_id,
        "content": content,
        "due": due,
        "priority": 1,
        "project_id": "p",
        "labels": ["home"],
    }


def _event(event_id: str, summary: str, start: str, all_day: bool = False) -> dict[str, object]:
    return {"id": event_id, "summary": summary, "start": start, "end": start, "all_day": all_day}


def _gcal_snapshot(repo: Repository, events: list[dict[str, object]]) -> None:
    repo.upsert_record(Record("gcal", "event_snapshot", "latest", {"events": events}, T0))


def _rows(session: Session, source: str) -> dict[str, tuple[str, str, date | None]]:
    rows = session.execute(
        text("SELECT ref, title, body, day FROM search_index WHERE source = :s"), {"s": source}
    )
    return {r[0]: (r[1], r[2], r[3]) for r in rows}


def test_todoist_projection_indexes_active_and_completed(
    repo: Repository, session: Session
) -> None:
    _snapshot(repo, T0, [_task("1", "Køb mælk"), _task("2", "Se film", "2026-12-01")])
    _snapshot(repo, T0 + timedelta(hours=1), [_task("2", "Se film", "2026-12-01")])
    repo.upsert_record(
        Record(
            "todoist",
            "task_completed",
            "9@x",
            {"id": "9", "content": "Ring til tandlægen"},
            T0 - timedelta(days=3),
        )
    )
    assert reindex(repo, ["todoist"], CPH) == {"todoist": (3, 0)}
    rows = _rows(session, "todoist")
    assert rows["task:2"] == ("Se film", "home", date(2026, 12, 1))
    assert "task:1" not in rows  # completed, so only its done: row exists
    done = {title: day for ref, (title, _, day) in rows.items() if ref.startswith("done:")}
    assert done == {"Køb mælk": date(2026, 11, 22), "Ring til tandlægen": date(2026, 11, 19)}


def test_calendar_projection_indexes_history_and_snapshot(
    repo: Repository, session: Session
) -> None:
    repo.upsert_record(
        Record(
            "gcal",
            "event_history",
            "h1@2026-10-01T09:00:00+02:00",
            _event("h1", "Tandlæge", "2026-10-01T09:00:00+02:00"),
            datetime(2026, 10, 1, 7, tzinfo=UTC),
        )
    )
    _gcal_snapshot(
        repo,
        [
            _event("e2", "Fødselsdag", "2026-12-24", all_day=True),
            _event("h1", "Tandlæge", "2026-10-01T09:00:00+02:00"),
        ],
    )
    assert reindex(repo, ["calendar"], CPH) == {"calendar": (2, 0)}
    assert _rows(session, "calendar") == {
        "h1@2026-10-01T09:00:00+02:00": ("Tandlæge", "09:00", date(2026, 10, 1)),
        "e2@2026-12-24": ("Fødselsdag", "all day", date(2026, 12, 24)),
    }


def test_reindex_is_idempotent_and_removes_vanished_rows(
    repo: Repository, session: Session
) -> None:
    _gcal_snapshot(
        repo,
        [_event("a", "Møde", "2026-12-02T10:00:00+01:00"), _event("b", "Frokost", "2026-12-03")],
    )
    _snapshot(repo, T0, [_task("1", "Skriv rapport")])
    assert reindex(repo, None, CPH) == {"todoist": (1, 0), "calendar": (2, 0)}
    first = {s: _rows(session, s) for s in ("todoist", "calendar")}
    assert reindex(repo, None, CPH) == {"todoist": (1, 0), "calendar": (2, 0)}
    assert {s: _rows(session, s) for s in ("todoist", "calendar")} == first

    _gcal_snapshot(repo, [_event("a", "Møde flyttet", "2026-12-02T10:00:00+01:00")])
    assert reindex(repo, ["calendar"], CPH) == {"calendar": (1, 1)}
    assert [t for t, _, _ in _rows(session, "calendar").values()] == ["Møde flyttet"]
    assert len(_rows(session, "todoist")) == 1  # other sources untouched

    _gcal_snapshot(repo, [])
    assert reindex(repo, ["calendar"], CPH) == {"calendar": (0, 1)}
    assert _rows(session, "calendar") == {}


def test_reindex_rejects_unknown_source(repo: Repository) -> None:
    with pytest.raises(ValueError, match="nope"):
        reindex(repo, ["nope"], CPH)


def test_danish_stemming_matches_forms_of_film(repo: Repository, session: Session) -> None:
    repo.sync_search_source(
        "t",
        [
            SearchDoc("1", "Film"),
            SearchDoc("2", "Alle filmene vi vil se"),
            SearchDoc("3", "Biograf", body="en god film i aften"),
            SearchDoc("4", "Indkøb"),
        ],
    )
    assert _match(session, "film") == {"Film", "Alle filmene vi vil se", "Biograf"}
    assert _match(session, "FILMENE") == {"Film", "Alle filmene vi vil se", "Biograf"}


def test_danish_letters_match_unaccented_equivalents(repo: Repository, session: Session) -> None:
    repo.sync_search_source(
        "t",
        [
            SearchDoc("1", "Smørrebrød på Ærø"),
            SearchDoc("2", "Smorrebrod pa Aero"),
            SearchDoc("3", "Gå en tur"),
            SearchDoc("4", "Ga en tur"),
        ],
    )
    assert _match(session, "smørrebrød") == {"Smørrebrød på Ærø", "Smorrebrod pa Aero"}
    assert _match(session, "smorrebrod") == {"Smørrebrød på Ærø", "Smorrebrod pa Aero"}
    assert _match(session, "Ærø") == {"Smørrebrød på Ærø", "Smorrebrod pa Aero"}
    assert _match(session, "tur") == {"Gå en tur", "Ga en tur"}


def test_source_and_ref_are_unique(repo: Repository, session: Session) -> None:
    repo.sync_search_source("t", [SearchDoc("1", "a"), SearchDoc("1", "b")])
    assert _rows(session, "t") == {"1": ("b", "", None)}
    repo.sync_search_source("u", [SearchDoc("1", "c")])
    assert _rows(session, "u") == {"1": ("c", "", None)}


@pytest.fixture
def alembic_config(database_url: str) -> Config:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


def test_migration_creates_and_drops_search_index(engine: Engine, alembic_config: Config) -> None:
    def indexes() -> set[str]:
        return {i["name"] for i in inspect(engine).get_indexes("search_index")}

    assert {"ix_search_index_tsv", "ix_search_index_title_trgm"} <= indexes()
    try:
        command.downgrade(alembic_config, "0012")
        assert "search_index" not in inspect(engine).get_table_names()
        with engine.connect() as conn:
            assert (
                conn.execute(
                    text("SELECT count(*) FROM pg_proc WHERE proname = 'immutable_unaccent'")
                ).scalar_one()
                == 0
            )
    finally:
        command.upgrade(alembic_config, "head")
    assert {"ix_search_index_tsv", "ix_search_index_title_trgm"} <= indexes()
