from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import save_checkin
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.test_mcp import connect

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


async def test_get_checkins_tool(database_url: str, session: Session) -> None:
    app = create_app(
        Settings(database_url=database_url, home_lat=55.68, home_lon=12.57),
        clock=FixedClock(NOW),
    )

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    save_checkin(Repository(session), NOW, "Europe/Copenhagen", None, 4, 2, "hi")
    session.flush()
    try:
        async with connect(app) as client:
            names = {t.name for t in (await client.list_tools()).tools}
            result = await client.call_tool("get_checkins", {"days": 7})
            bad = await client.call_tool("get_checkins", {"days": 0})
    finally:
        app.state.engine.dispose()

    assert "get_checkins" in names
    entry = {"date": "2026-11-24", "mood": 4, "energy": 2, "note": "hi"}
    assert result.structured_content == {"entries": [entry], "today": entry}
    assert bad.is_error is True
