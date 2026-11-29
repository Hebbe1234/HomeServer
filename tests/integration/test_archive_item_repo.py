from datetime import timedelta

from sqlalchemy.orm import Session

from homeserver.store.repo import Repository
from tests.helpers import T0


def test_upsert_and_get_archive_item(session: Session) -> None:
    repo = Repository(session)
    assert repo.get_archive_item(5) is None
    repo.upsert_archive_item(5, "https://a/b", "failed", None, None, T0, "HTTP 500")
    item = repo.get_archive_item(5)
    assert item is not None
    assert (item.status, item.path, item.bytes, item.error) == ("failed", None, None, "HTTP 500")
    repo.upsert_archive_item(
        5, "https://a/b", "saved", "/d/5.html", 99, T0 + timedelta(hours=1), None
    )
    item = repo.get_archive_item(5)
    assert item is not None
    assert (item.status, item.path, item.bytes, item.error) == ("saved", "/d/5.html", 99, None)
    assert item.fetched_at == T0 + timedelta(hours=1)


def test_list_archive_items_maps_id_to_status(session: Session) -> None:
    repo = Repository(session)
    repo.upsert_archive_item(1, "https://a", "saved", "/d/1.html", 9, T0, None)
    repo.upsert_archive_item(2, "https://b", "failed", None, None, T0, "x")
    assert repo.list_archive_statuses() == {1: "saved", 2: "failed"}
