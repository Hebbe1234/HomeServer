from datetime import UTC, datetime

import httpx
import pytest
import respx
from pydantic import SecretStr

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.gcal.client import EVENTS_URL, TOKEN_URL, GcalAuthError
from homeserver.sources.gcal.source import SNAPSHOT_KIND, GcalSource

NOW = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


def _source(token: str | None = "refresh") -> GcalSource:  # noqa: S107 - test value
    return GcalSource("cid", "secret", lambda: token, 15, 45, now=lambda: NOW)


def _settings(**extra: object) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )


async def test_fetch_returns_one_snapshot_of_events() -> None:
    body = {
        "items": [
            {
                "id": "e1",
                "summary": "Dentist",
                "start": {"dateTime": "2026-11-23T09:00:00+01:00"},
                "end": {"dateTime": "2026-11-23T10:00:00+01:00"},
            }
        ]
    }
    with respx.mock:
        respx.post(TOKEN_URL).respond(json={"access_token": "at"})
        respx.get(EVENTS_URL).respond(json=body)
        records = await _source().fetch()
    assert len(records) == 1
    record = records[0]
    assert (record.source, record.kind) == ("gcal", SNAPSHOT_KIND)
    assert record.observed_at == NOW
    assert record.payload["events"] == [
        {
            "id": "e1",
            "summary": "Dentist",
            "start": "2026-11-23T09:00:00+01:00",
            "end": "2026-11-23T10:00:00+01:00",
            "all_day": False,
        }
    ]


async def test_no_stored_token_is_skipped_without_calling_google() -> None:
    with respx.mock:  # any request would raise: no routes are registered
        assert await _source(token=None).fetch() == []


async def test_rejected_refresh_token_raises_auth_error() -> None:
    with respx.mock:
        respx.post(TOKEN_URL).respond(status_code=400, json={"error": "invalid_grant"})
        with pytest.raises(GcalAuthError):
            await _source().fetch()


async def test_network_failure_is_not_swallowed() -> None:
    with respx.mock:
        respx.post(TOKEN_URL).mock(side_effect=httpx.ConnectError("boom"))
        with pytest.raises(Exception, match="token request failed"):
            await _source().fetch()


def test_registered_only_with_client_id_and_secret() -> None:
    names = [s.name for s in default_registry(_settings()).all()]
    assert "gcal" not in names
    only_id = default_registry(_settings(google_client_id="cid"))
    assert "gcal" not in [s.name for s in only_id.all()]
    full = default_registry(_settings(google_client_id="cid", google_client_secret=SecretStr("s")))
    assert "gcal" in [s.name for s in full.all()]
