from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
import respx

from homeserver.sources.simkl.client import SimklClient, SimklFetchError
from homeserver.sources.simkl.source import SimklSource, State

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
STAMP = "2026-12-28T10:00:00Z"
SHOW = {
    "status": "completed",
    "user_rating": 8,
    "user_rated_at": STAMP,
    "added_to_watchlist_at": "2026-12-01T10:00:00Z",
    "last_watched_at": STAMP,
    "watched_episodes_count": 2,
    "total_episodes_count": 2,
    "show": {"title": "A Show", "year": 2005, "ids": {"simkl": 7, "imdb": "tt1", "tmdb": "2"}},
    "seasons": [{"number": 1, "episodes": [{"number": 1, "watched_at": STAMP}, {"number": 2}]}],
}


class FakeClient:
    def __init__(self, activities: str = STAMP, items: list[Any] | None = None) -> None:
        self.activities_value = activities
        self.items = [SHOW] if items is None else items
        self.item_calls = 0

    async def activities(self) -> str:
        return self.activities_value

    async def all_items(self, kind: str) -> list[Any]:
        self.item_calls += 1
        return self.items if kind == "shows" else []


def source(client: FakeClient, state: State = (None, None)) -> SimklSource:
    return SimklSource(lambda: state, client, now=lambda: NOW)


async def test_fetch_maps_shows_and_watched_episodes() -> None:
    records = await source(FakeClient()).fetch()
    by_kind = {r.kind: [x for x in records if x.kind == r.kind] for r in records}
    (series,) = by_kind["series"]
    assert series.external_id == "7"
    assert series.payload["title"] == "A Show"
    assert series.payload["status"] == "completed"
    assert series.payload["rating"] == 8
    assert series.payload["type"] == "shows"
    assert series.observed_at == datetime(2026, 12, 1, 10, tzinfo=UTC)
    # An episode without a watched time is not a watch.
    (episode,) = by_kind["episode_watch"]
    assert episode.external_id == "7:1x1"
    assert episode.observed_at == datetime(2026, 12, 28, 10, tzinfo=UTC)
    (marker,) = by_kind["sync"]
    assert marker.payload == {"activities": STAMP}


async def test_unchanged_activities_fetch_no_lists_and_prune_nothing() -> None:
    client = FakeClient()
    subject = source(client, (NOW - timedelta(days=2), STAMP))
    records = await subject.fetch()
    assert [r.kind for r in records] == ["sync"]
    assert client.item_calls == 0
    assert subject.full is False


async def test_checks_at_most_once_a_day() -> None:
    client = FakeClient(activities="newer")
    assert await source(client, (NOW - timedelta(hours=23), STAMP)).fetch() == []
    assert client.item_calls == 0


async def test_refresh_token_then_bearer_and_app_parameters() -> None:
    with respx.mock as mock:
        token = mock.post("https://api.simkl.com/oauth2/token").respond(json={"access_token": "at"})
        activities = mock.get("https://api.simkl.com/sync/activities").respond(json={"all": STAMP})
        async with httpx.AsyncClient() as http:
            client = SimklClient("cid", "rt", http)
            assert await client.activities() == STAMP
            assert await client.activities() == STAMP
    assert token.call_count == 1
    assert parse_qs(token.calls[0].request.content.decode())["refresh_token"] == ["rt"]
    request = activities.calls[0].request
    assert request.headers["authorization"] == "Bearer at"
    assert request.url.params["client_id"] == "cid"
    assert request.url.params["app-name"] == "homeserver"


async def test_errors_name_the_status_and_no_secret() -> None:
    with respx.mock as mock:
        mock.post("https://api.simkl.com/oauth2/token").respond(401, json={"error": "rt"})
        async with httpx.AsyncClient() as http:
            with pytest.raises(SimklFetchError) as caught:
                await SimklClient("cid", "rt", http).activities()
    assert str(caught.value) == "simkl token failed: HTTP 401"
