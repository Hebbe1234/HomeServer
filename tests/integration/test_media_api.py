from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.media import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.media import get_media_shelves
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
JF = "http://jellyfin.test:8096"
KEY = "supersecretkey"


def mid(n: int) -> str:
    return f"{n:032x}"


@pytest.fixture
def settings(database_url: str, tmp_path: Path) -> Settings:
    return Settings(  # type: ignore[call-arg]
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        jellyfin_url=JF,
        jellyfin_api_key=KEY,
        media_poster_dir=str(tmp_path / "posters"),
    )


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def app(settings: Settings, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


def media(
    session: Session,
    n: int,
    title: str,
    *,
    genres: list[str] | None = None,
    added_days_ago: int = 1,
    poster: bool = True,
    overview: str | None = "Plot.",
    kind: str = "movie",
) -> None:
    added = NOW - timedelta(days=added_days_ago)
    Repository(session).upsert_record(
        Record(
            "jellyfin",
            "media",
            f"jellyfin-media:{mid(n)}",
            {
                "kind": kind,
                "title": title,
                "year": 2020,
                "genres": genres or [],
                "overview": overview,
                "runtime_min": 100,
                "rating": 7.5,
                "official_rating": "PG",
                "has_poster": poster,
                "added": added.isoformat(),
            },
            added,
        )
    )


def seed(session: Session) -> None:
    for n in range(1, 5):
        media(session, n, f"Drama {n}", genres=["Drama"], added_days_ago=n + 1)
    media(session, 5, "Lonely Comedy", genres=["Comedy"], added_days_ago=1, poster=False)
    media(session, 6, "Newest No Plot", genres=["Comedy"], added_days_ago=0, overview=None)
    Repository(session).mark_success("jellyfin", NOW - timedelta(minutes=10))
    session.flush()


def test_none_without_media(settings: Settings, session: Session, clock: FixedClock) -> None:
    assert get_media_shelves(Repository(session), settings, clock) is None


def test_shelves(settings: Settings, session: Session, clock: FixedClock) -> None:
    seed(session)
    r = get_media_shelves(Repository(session), settings, clock)
    assert r is not None
    assert r.total == 6 and r.stale is False
    # newest overall lacks a plot, next newest lacks a poster: hero is the newest usable item
    assert r.hero is not None and r.hero.title == "Drama 1"
    assert [i.title for i in r.recent][:3] == ["Newest No Plot", "Lonely Comedy", "Drama 1"]
    # Comedy has 2 items (< 3) so only Drama gets a shelf, sorted by title
    assert [g.genre for g in r.genres] == ["Drama"]
    assert [i.title for i in r.genres[0].items] == ["Drama 1", "Drama 2", "Drama 3", "Drama 4"]


def test_items_lists_every_title_sorted(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    for n in range(1, 16):
        media(session, n, f"Film {n:02d}", genres=["Action"])
    session.flush()
    r = get_media_shelves(Repository(session), settings, clock)
    assert r is not None and len(r.items) == 15 and len(r.genres[0].items) == 12
    assert [i.title for i in r.items] == sorted(i.title for i in r.items)


def test_genre_shelf_capped_at_twelve(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    for n in range(1, 16):
        media(session, n, f"Film {n:02d}", genres=["Action"])
    session.flush()
    r = get_media_shelves(Repository(session), settings, clock)
    assert r is not None and len(r.genres[0].items) == 12
    assert len(r.recent) == 15


def test_stale_after_max_age(settings: Settings, session: Session, clock: FixedClock) -> None:
    seed(session)
    Repository(session).mark_success("jellyfin", NOW - timedelta(minutes=1441))
    session.flush()
    r = get_media_shelves(Repository(session), settings, clock)
    assert r is not None and r.stale is True


def test_api_media_404_when_empty(app: FastAPI) -> None:
    from fastapi.testclient import TestClient

    r = TestClient(app, base_url="http://localhost").get("/media")
    assert r.status_code == 404 and r.json()["detail"] == "no media data yet"


def test_api_media_returns_shelves(app: FastAPI, session: Session) -> None:
    from fastapi.testclient import TestClient

    seed(session)
    body = TestClient(app, base_url="http://localhost").get("/media").json()
    assert body["hero"]["id"] == mid(1)
    assert body["genres"][0]["genre"] == "Drama"
    assert body["total"] == 6 and body["stale"] is False


def test_poster_proxied_then_cached(
    app: FastAPI, session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    from fastapi.testclient import TestClient

    seed(session)
    client = TestClient(app, base_url="http://localhost")
    with respx.mock() as router:
        route = router.get(
            f"{JF}/Items/{mid(1)}/Images/Primary", params={"maxWidth": "400"}
        ).respond(content=b"JPEGDATA", headers={"content-type": "image/jpeg"})
        first = client.get(f"/media/{mid(1)}/poster")
        second = client.get(f"/media/{mid(1)}/poster")
        assert route.call_count == 1
        assert route.calls[0].request.headers["X-Emby-Token"] == KEY
    for r in (first, second):
        assert r.status_code == 200 and r.content == b"JPEGDATA"
        assert r.headers["cache-control"] == "max-age=86400"
        assert KEY not in str(r.headers)
    assert KEY not in caplog.text


@pytest.mark.parametrize("bad", ["abc", "../../etc/passwd", "G" * 32, "A" * 32, mid(99)])
def test_poster_bad_or_unknown_id_makes_no_request(
    app: FastAPI, session: Session, bad: str
) -> None:
    from fastapi.testclient import TestClient

    seed(session)
    with respx.mock(assert_all_called=False) as router:
        route = router.route().respond(200)
        r = TestClient(app, base_url="http://localhost").get(f"/media/{bad}/poster")
        assert route.call_count == 0
    assert r.status_code in (404, 422)


def test_poster_item_without_poster_404(app: FastAPI, session: Session) -> None:
    from fastapi.testclient import TestClient

    seed(session)
    with respx.mock(assert_all_called=False) as router:
        route = router.route().respond(200)
        r = TestClient(app, base_url="http://localhost").get(f"/media/{mid(5)}/poster")
        assert route.call_count == 0
    assert r.status_code == 404


def test_poster_upstream_error_hides_key(app: FastAPI, session: Session) -> None:
    from fastapi.testclient import TestClient

    seed(session)
    with respx.mock() as router:
        router.get(f"{JF}/Items/{mid(1)}/Images/Primary").mock(side_effect=httpx.ConnectError("x"))
        r = TestClient(app, base_url="http://localhost").get(f"/media/{mid(1)}/poster")
    assert r.status_code == 502 and KEY not in r.text


def storage(session: Session, *ids: str) -> None:
    items = [
        {"id": i, "kind": "movie", "title": i, "year": 2020, "size_bytes": n, "seasons": []}
        for n, i in enumerate(ids, start=1)
    ]
    Repository(session).upsert_record(
        Record("jellyfin", "storage", "jellyfin-storage", {"items": items}, NOW)
    )
    session.flush()


def disks(session: Session, **paths: int) -> None:
    rows = [
        {"path": p, "total_bytes": 1000, "used_bytes": used, "free_bytes": 1000 - used}
        for p, used in paths.items()
    ]
    Repository(session).upsert_record(Record("server", "metrics", "host", {"disks": rows}, NOW))
    session.flush()


def test_api_storage_404_before_first_read(app: FastAPI, session: Session) -> None:
    from fastapi.testclient import TestClient

    seed(session)
    r = TestClient(app, base_url="http://localhost").get("/media/storage")
    assert r.status_code == 404


def test_api_storage_biggest_first_with_totals_and_disk(app: FastAPI, session: Session) -> None:
    from fastapi.testclient import TestClient

    storage(session, "small", "big")
    disks(session, **{"/": 400, "/data": 600})
    body = TestClient(app, base_url="http://localhost").get("/media/storage").json()
    assert [i["title"] for i in body["items"]] == ["big", "small"]
    assert (body["movies_bytes"], body["series_bytes"]) == (3, 0)
    assert body["disk"] == {"total_bytes": 1000, "used_bytes": 600, "free_bytes": 400}


def test_storage_disk_falls_back_to_root_then_none(app: FastAPI, session: Session) -> None:
    from fastapi.testclient import TestClient

    client = TestClient(app, base_url="http://localhost")
    storage(session, "a")
    assert client.get("/media/storage").json()["disk"] is None
    disks(session, **{"/": 400})
    assert client.get("/media/storage").json()["disk"]["used_bytes"] == 400


def test_shelves_drop_titles_no_longer_on_disk(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    media(session, 1, "Still Here")
    media(session, 2, "Removed")
    storage(session, mid(1))
    r = get_media_shelves(Repository(session), settings, clock)
    assert r is not None and [i.title for i in r.items] == ["Still Here"]
