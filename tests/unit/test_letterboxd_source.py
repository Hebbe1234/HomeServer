from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.letterboxd.client import FilmEntry, LetterboxdFetchError
from homeserver.sources.letterboxd.source import LetterboxdSource

TZ = ZoneInfo("Europe/Copenhagen")


def entry(guid: str = "g1", rating: float | None = 3.5, watched: date = date(2026, 11, 23)):
    return FilmEntry(
        guid=guid,
        title="Heat",
        year=1995,
        watched_date=watched,
        rating=rating,
        rewatch=True,
        review_text="Great.",
        tmdb_id=949,
        link="https://letterboxd.com/u/film/heat/",
    )


class FakeFetch:
    def __init__(self, *batches: list[FilmEntry], error: Exception | None = None) -> None:
        self.batches = list(batches)
        self.usernames: list[str] = []
        self._error = error

    async def __call__(self, username: str) -> list[FilmEntry]:
        self.usernames.append(username)
        if self._error is not None:
            raise self._error
        return self.batches.pop(0)


def _source(fetch: FakeFetch) -> LetterboxdSource:
    return LetterboxdSource("sampleuser", TZ, 360, 1440, fetch)


async def test_maps_entry_to_record() -> None:
    fetch = FakeFetch([entry()])
    [record] = await _source(fetch).fetch()

    assert fetch.usernames == ["sampleuser"]
    assert (record.source, record.kind, record.external_id) == (
        "letterboxd",
        "film_watch",
        "film:heat|1995|2026-11-23",
    )
    # 12:00 Copenhagen in November (UTC+1).
    assert record.observed_at == datetime(2026, 11, 23, 11, 0, tzinfo=UTC)
    assert record.payload == {
        "title": "Heat",
        "year": 1995,
        "rating": 3.5,
        "rewatch": True,
        "tmdb_id": 949,
        "link": "https://letterboxd.com/u/film/heat/",
        "review_text": "Great.",
    }


async def test_summer_watch_date_uses_summer_offset() -> None:
    [record] = await _source(FakeFetch([entry(watched=date(2026, 7, 1))])).fetch()
    assert record.observed_at == datetime(2026, 7, 1, 10, 0, tzinfo=UTC)


async def test_idempotent_ids_and_edited_rating_changes_payload_only() -> None:
    source = _source(FakeFetch([entry(rating=3.5)], [entry(rating=4.5)]))
    [first] = await source.fetch()
    [second] = await source.fetch()

    assert first.external_id == second.external_id
    assert first.observed_at == second.observed_at
    assert first.payload["rating"] == 3.5
    assert second.payload["rating"] == 4.5


async def test_fetch_error_propagates() -> None:
    source = _source(FakeFetch(error=LetterboxdFetchError("letterboxd request failed: HTTP 500")))
    with pytest.raises(LetterboxdFetchError):
        await source.fetch()


def _settings(**extra: object) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )


def _names(settings: Settings) -> list[str]:
    return [s.name for s in default_registry(settings).all()]


def test_registered_with_username() -> None:
    assert "letterboxd" in _names(_settings(letterboxd_user="sampleuser"))


@pytest.mark.parametrize("user", [None, "", "  "])
def test_not_registered_without_username(user: str | None) -> None:
    extra = {} if user is None else {"letterboxd_user": user}
    assert "letterboxd" not in _names(_settings(**extra))


def test_defaults() -> None:
    s = _settings(letterboxd_user="")
    assert s.letterboxd_user is None
    assert (s.letterboxd_interval_minutes, s.letterboxd_max_age_minutes) == (360, 1440)


async def test_external_id_is_the_shared_watch_key() -> None:
    from homeserver.sources.letterboxd.keys import watch_key

    [record] = await _source(FakeFetch([entry(guid="anything")])).fetch()
    assert record.external_id == watch_key("Heat", 1995, date(2026, 11, 23))
