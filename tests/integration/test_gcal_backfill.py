from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

import httpx
import pytest
import respx
from pydantic import SecretStr
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.sources.gcal.backfill import HISTORY_KIND, backfill
from homeserver.sources.gcal.client import EVENTS_URL, TOKEN_URL, GcalFetchError
from homeserver.sources.gcal.source import SNAPSHOT_KIND
from homeserver.store.repo import Repository

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


def _settings() -> Settings:
    return Settings(
        database_url="postgresql://u@h/db",
        home_lat=1,
        home_lon=1,
        google_client_id="cid",
        google_client_secret=SecretStr("secret"),
    )


def _opener(session: Session):
    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    return open_repo


def _event(event_id: str, start: str, all_day: bool = False) -> dict[str, object]:
    key = "date" if all_day else "dateTime"
    return {"id": event_id, "summary": event_id, "start": {key: start}, "end": {key: start}}


def _pages() -> list[httpx.Response]:
    return [
        httpx.Response(
            200,
            json={
                "items": [
                    _event("a", "2025-03-01T09:00:00+01:00"),
                    _event("h", "2025-03-02", True),
                ],
                "nextPageToken": "p2",
            },
        ),
        httpx.Response(
            200,
            json={
                # Two expanded occurrences of one recurring event share the base id prefix.
                "items": [
                    _event("r_20250303", "2025-03-03T08:00:00Z"),
                    _event("r_20250310", "2025-03-10T08:00:00Z"),
                ]
            },
        ),
    ]


async def test_backfill_is_idempotent_and_leaves_snapshots_alone(session: Session) -> None:
    repo = Repository(session)
    repo.set_oauth_token("google", "refresh", "calendar", NOW)
    async with httpx.AsyncClient() as client:
        for _ in range(2):
            with respx.mock:
                respx.post(TOKEN_URL).respond(json={"access_token": "at"})
                respx.get(EVENTS_URL).mock(side_effect=_pages())
                count = await backfill(_opener(session), _settings(), 2, NOW, client)
            assert count == 4
    stored = repo.list_records("gcal", HISTORY_KIND)
    assert len(stored) == 4
    assert {r.external_id for r in stored} == {
        "a@2025-03-01T09:00:00+01:00",
        "h@2025-03-02",
        "r_20250303@2025-03-03T08:00:00Z",
        "r_20250310@2025-03-10T08:00:00Z",
    }
    assert repo.list_records("gcal", SNAPSHOT_KIND) == []


async def test_backfill_without_token_fails_cleanly(session: Session) -> None:
    async with httpx.AsyncClient() as client:
        with pytest.raises(GcalFetchError, match="refresh token"):
            await backfill(_opener(session), _settings(), 2, NOW, client)
