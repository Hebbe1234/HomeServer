from datetime import UTC, datetime
from pathlib import Path

import respx
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.sources.simkl.source import SimklSource
from homeserver.store.repo import Repository

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)


def series(key: str, title: str, status: str) -> Record:
    return Record("simkl", "series", key, {"title": title, "status": status}, NOW)


def test_series_endpoint_and_prune_of_removed_entries(database_url: str, session: Session) -> None:
    repo = Repository(session)
    for record in (series("1", "b show", "completed"), series("2", "A show", "plantowatch")):
        repo.upsert_record(record)
    app = create_app(Settings(database_url=database_url, home_lat=55.68, home_lon=12.57))
    app.dependency_overrides[get_repo] = lambda: repo
    client = TestClient(app, base_url="http://localhost")
    assert [s["title"] for s in client.get("/series").json()] == ["A show", "b show"]
    assert [s["title"] for s in client.get("/series?status=completed").json()] == ["b show"]

    source = SimklSource(lambda: (None, None), client=None)  # type: ignore[arg-type]
    source.prune(repo, [series("2", "A show", "plantowatch")])  # not a full run: keeps all
    assert len(repo.list_records("simkl", "series")) == 2
    source.full = True
    source.prune(repo, [series("2", "A show", "plantowatch")])
    assert [r.external_id for r in repo.list_records("simkl", "series")] == ["2"]
    app.state.engine.dispose()


def test_series_poster_only_for_listed_series(
    database_url: str, session: Session, tmp_path: Path
) -> None:
    repo = Repository(session)
    repo.upsert_record(
        Record("simkl", "series", "1", {"title": "S", "status": "watching", "tmdb_id": "1396"}, NOW)
    )
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        tmdb_api_key=SecretStr("k"),
        media_poster_dir=str(tmp_path),
    )
    app = create_app(settings)
    app.dependency_overrides[get_repo] = lambda: repo
    client = TestClient(app, base_url="http://localhost")
    with respx.mock as mock:
        mock.get(url__startswith="https://api.themoviedb.org/3/tv/1396").respond(
            json={"poster_path": "/abc.jpg"}
        )
        mock.get("https://image.tmdb.org/t/p/w342/abc.jpg").respond(content=b"img")
        assert client.get("/series/poster/1396").content == b"img"
        assert client.get("/series/poster/5").status_code == 404
    app.state.engine.dispose()
