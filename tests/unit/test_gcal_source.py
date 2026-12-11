from datetime import UTC, datetime

import httpx
import pytest
import respx
from pydantic import SecretStr

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.gcal.client import EVENTS_URL, TOKEN_URL, GcalAuthError, GcalFetchError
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


async def test_backfill_stores_event_history_for_the_window_idempotently() -> None:
    body = {
        "items": [
            {
                "id": "e1",
                "summary": "Dentist",
                "start": {"dateTime": "2026-11-20T09:00:00+01:00"},
                "end": {"dateTime": "2026-11-20T10:00:00+01:00"},
            }
        ]
    }
    start = datetime(2026, 11, 19, 23, 0, tzinfo=UTC)
    end = datetime(2026, 11, 20, 23, 0, tzinfo=UTC)
    with respx.mock:
        respx.post(TOKEN_URL).respond(json={"access_token": "at"})
        route = respx.get(EVENTS_URL).respond(json=body)
        first = await _source().backfill(start, end)
        second = await _source().backfill(start, end)
    params = route.calls[0].request.url.params
    assert params["timeMin"].startswith("2026-11-19T23:00:00")
    assert params["timeMax"].startswith("2026-11-20T23:00:00")
    assert [(r.kind, r.external_id) for r in first] == [
        ("event_history", "e1@2026-11-20T09:00:00+01:00")
    ]
    assert [r.external_id for r in second] == [r.external_id for r in first]


async def test_backfill_without_a_refresh_token_fails() -> None:
    with pytest.raises(GcalFetchError):
        await _source(token=None).backfill(NOW, NOW)


async def test_series_instances_are_emitted_at_most_daily() -> None:
    from datetime import timedelta

    from tests.unit.test_gcal_client import SERIES_BODY

    clock = [NOW]
    source = GcalSource("cid", "secret", lambda: "r", 15, 45, now=lambda: clock[0])
    with respx.mock:
        respx.post(TOKEN_URL).respond(json={"access_token": "at"})

        def answer(request: httpx.Request) -> httpx.Response:
            if request.url.params.get("showDeleted") == "true":
                return httpx.Response(200, json=SERIES_BODY)
            return httpx.Response(200, json={"items": []})

        route = respx.get(EVENTS_URL).mock(side_effect=answer)
        first = await source.fetch()
        clock[0] = NOW + timedelta(minutes=15)
        second = await source.fetch()
        clock[0] = NOW + timedelta(days=1)
        third = await source.fetch()
    series = [r for r in first if r.kind == "series_instance"]
    assert [(r.external_id, r.payload["status"]) for r in series] == [
        ("s1_20261101T090000Z", "cancelled"),
        ("s1_20261108T090000Z", "moved"),
        ("s1_20261115T090000Z", "confirmed"),
    ]
    assert series[0].observed_at == datetime(2026, 11, 1, 9, 0, tzinfo=UTC)
    assert [r.kind for r in second] == [SNAPSHOT_KIND]
    assert len([r for r in third if r.kind == "series_instance"]) == 3
    assert len(route.calls) == 5  # snapshot+series, snapshot, snapshot+series


def test_series_window_setting_defaults_to_56_days() -> None:
    assert _settings().gcal_series_window_days == 56
