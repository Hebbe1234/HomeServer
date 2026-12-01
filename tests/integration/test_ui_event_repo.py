from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.repo import Repository

D1 = date(2026, 11, 30)


def rows(session: Session) -> list[tuple[str, str, str, int]]:
    result = session.execute(
        text("SELECT card_id, kind, device_id, count FROM ui_event_daily ORDER BY 1, 2, 3")
    )
    return [(r[0], r[1], r[2], r[3]) for r in result]


def test_add_ui_events_upsert_increments(session: Session) -> None:
    repo = Repository(session)
    repo.add_ui_events({(D1, "weather", "view", "dev1"): 2, (D1, "tasks", "tap", "dev1"): 1})
    repo.add_ui_events({(D1, "weather", "view", "dev1"): 3, (D1, "weather", "view", "dev2"): 1})

    assert rows(session) == [
        ("tasks", "tap", "dev1", 1),
        ("weather", "view", "dev1", 5),
        ("weather", "view", "dev2", 1),
    ]


def test_prune_ui_events_deletes_older_days(session: Session) -> None:
    repo = Repository(session)
    repo.add_ui_events({(date(2026, 1, 1), "a", "view", "d"): 1, (D1, "a", "view", "d"): 1})

    assert repo.prune_ui_events(date(2026, 6, 1)) == 1
    assert rows(session) == [("a", "view", "d", 1)]
