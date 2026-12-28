from datetime import UTC, date, datetime

from sqlalchemy.orm import Session

from homeserver.queries import get_now_streaming
from homeserver.sources.base import Record
from homeserver.store.repo import Repository

AT = datetime(2026, 12, 4, 3, 0, tzinfo=UTC)
TODAY = date(2026, 12, 4)


def _list(repo: Repository, uri: str) -> None:
    repo.upsert_record(
        Record("letterboxd", "film_watchlist", f"watchlist:{uri}", {"title": uri, "link": uri}, AT)
    )


def _film(repo: Repository, uri: str, since: str | None, title: str = "T") -> None:
    payload = {
        "title": title,
        "year": 2000,
        "tmdb_id": 1,
        "providers": [{"id": 8, "name": "Netflix"}],
        "my_services": ["Netflix"] if since else [],
        "available_since": since,
    }
    repo.upsert_record(Record("streaming", "film_streaming", uri, payload, AT))


def test_only_films_in_my_set_on_the_watchlist_within_window(session: Session) -> None:
    repo = Repository(session)
    for uri in ("a", "b", "c", "old"):
        _list(repo, uri)
    _film(repo, "a", "2026-12-01", "Alpha")
    _film(repo, "b", None, "Beta")  # not in my set
    _film(repo, "c", "2026-12-03", "Gamma")
    _film(repo, "old", "2026-09-01", "Old")
    _film(repo, "gone", "2026-12-03", "Gone")  # removed from the watchlist
    films = get_now_streaming(repo, TODAY, since_days=30)
    assert [(f.title, f.available_since, f.services) for f in films] == [
        ("Gamma", date(2026, 12, 3), ["Netflix"]),
        ("Alpha", date(2026, 12, 1), ["Netflix"]),
    ]
    assert [f.title for f in get_now_streaming(repo, TODAY, since_days=1)] == ["Gamma"]


def test_empty_when_never_run(session: Session) -> None:
    assert get_now_streaming(Repository(session), TODAY) == []


def test_a_film_that_jellyfin_has_is_linked_there_first(session: Session) -> None:
    repo = Repository(session)
    _list(repo, "a")
    _film(repo, "a", "2026-12-01", "Alpha")
    repo.upsert_record(
        Record("jellyfin", "film", "jellyfin:abc", {"title": "Alpha", "tmdb_id": 1}, AT)
    )
    films = get_now_streaming(repo, TODAY, public_host="hub.example.com")
    assert [w.service for w in films[0].watch] == ["Jellyfin", "Netflix"]
