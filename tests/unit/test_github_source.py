import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.github.client import (
    SEARCH_URL,
    GithubCounts,
    GithubFetchError,
    fetch_counts,
)
from homeserver.sources.github.source import GithubSource

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
FIXTURE = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "github" / "search_issues.json").read_text()
)


def _total(n: int) -> dict[str, Any]:
    return {**FIXTURE, "total_count": n}


async def test_fetch_counts_runs_one_search_per_number() -> None:
    with respx.mock:
        route = respx.get(SEARCH_URL)
        route.side_effect = [
            httpx.Response(200, json=_total(5)),
            httpx.Response(200, json=_total(2)),
            httpx.Response(200, json=_total(9)),
            httpx.Response(200, json=_total(120)),
        ]
        async with httpx.AsyncClient() as client:
            counts = await fetch_counts(client, "o/r", NOW)

    assert counts == GithubCounts(backlog=5, ideas=2, merged_24h=9, merged_total=120)
    queries = [call.request.url.params["q"] for call in route.calls]
    assert queries[0] == "repo:o/r is:issue is:open -label:idea"
    assert queries[1] == "repo:o/r is:issue is:open label:idea"
    since = (NOW - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert queries[2] == f"repo:o/r is:pr is:merged merged:>={since}"
    assert queries[3] == "repo:o/r is:pr is:merged"
    assert all(call.request.url.params["per_page"] == "1" for call in route.calls)


@pytest.mark.parametrize("status", [401, 403, 500])
async def test_fetch_counts_http_error_raises(status: int) -> None:
    with respx.mock:
        respx.get(SEARCH_URL).respond(status)
        async with httpx.AsyncClient() as client:
            with pytest.raises(GithubFetchError, match=str(status)):
                await fetch_counts(client, "o/r", NOW)


async def test_fetch_counts_network_error_raises() -> None:
    with respx.mock:
        respx.get(SEARCH_URL).mock(side_effect=httpx.ConnectError("boom"))
        async with httpx.AsyncClient() as client:
            with pytest.raises(GithubFetchError, match="ConnectError"):
                await fetch_counts(client, "o/r", NOW)


async def test_fetch_counts_bad_body_raises() -> None:
    with respx.mock:
        respx.get(SEARCH_URL).respond(json={"nope": 1})
        async with httpx.AsyncClient() as client:
            with pytest.raises(GithubFetchError, match="total_count"):
                await fetch_counts(client, "o/r", NOW)


async def test_source_produces_one_record_with_counts() -> None:
    seen: list[tuple[str, datetime]] = []

    async def fake(repo: str, now: datetime) -> GithubCounts:
        seen.append((repo, now))
        return GithubCounts(backlog=4, ideas=1, merged_24h=3, merged_total=40)

    source = GithubSource("tok", "o/r", 30, 120, fetch_counts=fake, now=lambda: NOW)
    [record] = await source.fetch()

    assert (record.source, record.kind) == ("github", "dev_activity")
    assert record.external_id == NOW.isoformat()
    assert record.observed_at == NOW
    assert record.payload == {"backlog": 4, "ideas": 1, "merged_24h": 3, "merged_total": 40}
    assert seen == [("o/r", NOW)]
    assert (source.interval_minutes, source.max_age_minutes) == (30, 120)


async def test_default_fetch_sends_token_and_never_leaks_it_in_errors() -> None:
    source = GithubSource("sekrit-token", "o/r", 30, 120, now=lambda: NOW)
    with respx.mock:
        route = respx.get(SEARCH_URL).respond(401, json={"message": "Bad credentials"})
        with pytest.raises(GithubFetchError) as exc:
            await source.fetch()

    assert route.calls[0].request.headers["authorization"] == "Bearer sekrit-token"
    assert "sekrit-token" not in str(exc.value)
    assert "sekrit-token" not in repr(exc.value)


def _settings(**extra: object) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )


def test_registry_without_token_has_no_github() -> None:
    assert "github" not in [s.name for s in default_registry(_settings()).all()]


def test_registry_with_token_has_github() -> None:
    settings = _settings(**{"github_token": "tok"})
    [source] = [s for s in default_registry(settings).all() if s.name == "github"]
    assert (source.interval_minutes, source.max_age_minutes) == (30, 120)
    assert settings.github_repo == "Hebbe1234/HomeServer"


def test_blank_token_is_unset() -> None:
    assert _settings(**{"github_token": "  "}).github_token is None
