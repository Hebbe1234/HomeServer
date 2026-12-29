import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.repo import Repository

T0 = datetime(2027, 1, 5, 12, 0, tzinfo=UTC)
START, END = date(2027, 3, 12), date(2027, 3, 15)


@pytest.fixture
def repo(session: Session) -> Repository:
    return Repository(session)


def _trip(repo: Repository, items: list[str] | None = None) -> int:
    return repo.add_trip("Berlin", "Berlin", START, END, None, items or [], T0).id


def test_add_get_list_and_update_trip(repo: Repository) -> None:
    trip = repo.add_trip("  Berlin  ", "Berlin", START, END, "train", ["Passport"], T0)
    assert trip.name == "Berlin" and trip.lat is None and trip.note == "train"
    assert repo.get_trip(trip.id) == trip
    assert [t.id for t in repo.list_trips()] == [trip.id]
    changed = repo.update_trip(trip.id, {"destination": "Paris", "lat": 48.85, "lon": 2.35})
    assert changed is not None and changed.destination == "Paris" and changed.lat == 48.85
    assert repo.update_trip(999, {"name": "x"}) is None


def test_list_orders_by_start_date(repo: Repository) -> None:
    late = repo.add_trip("Late", "X", date(2027, 6, 1), date(2027, 6, 2), None, [], T0)
    early = repo.add_trip("Early", "X", date(2027, 4, 1), date(2027, 4, 2), None, [], T0)
    assert [t.id for t in repo.list_trips()] == [early.id, late.id]


@pytest.mark.parametrize("bad", [{"name": " "}, {"end_date": date(2027, 3, 1)}])
def test_invalid_trip_updates_raise(repo: Repository, bad: dict[str, object]) -> None:
    trip_id = _trip(repo)
    with pytest.raises(ValueError):
        repo.update_trip(trip_id, bad)


def test_end_before_start_rejected_on_add(repo: Repository) -> None:
    with pytest.raises(ValueError):
        repo.add_trip("x", "y", END, START, None, [], T0)


def test_bookings_add_and_delete(repo: Repository) -> None:
    trip_id = _trip(repo)
    booking = repo.add_trip_booking(
        trip_id, "hotel", "Hotel Mitte", "ABC123", datetime(2027, 3, 12, 15, tzinfo=UTC), None
    )
    assert [b.id for b in repo.list_trip_bookings(trip_id)] == [booking.id]
    assert repo.delete_trip_booking(trip_id, booking.id) is True
    assert repo.delete_trip_booking(trip_id, booking.id) is False
    with pytest.raises(ValueError):
        repo.add_trip_booking(999, "hotel", "x", None, None, None)


def test_pack_items_keep_order_toggle_rename_delete(repo: Repository) -> None:
    trip_id = _trip(repo, ["Passport", "Charger"])
    items = repo.list_trip_pack_items(trip_id)
    assert [i.text for i in items] == ["Passport", "Charger"]
    assert [i.position for i in items] == [0, 1]
    added = repo.add_trip_pack_item(trip_id, "Umbrella")
    assert added.position == 2
    done = repo.update_trip_pack_item(trip_id, items[0].id, {"packed": True, "text": "Passport!"})
    assert done is not None and done.packed is True and done.text == "Passport!"
    assert repo.update_trip_pack_item(trip_id, 999, {"packed": True}) is None
    assert repo.delete_trip_pack_item(trip_id, items[1].id) is True
    assert repo.delete_trip_pack_item(trip_id, items[1].id) is False
    assert [i.text for i in repo.list_trip_pack_items(trip_id)] == ["Passport!", "Umbrella"]


def test_item_of_another_trip_is_not_touched(repo: Repository) -> None:
    a, b = _trip(repo, ["A1"]), _trip(repo, ["B1"])
    item_b = repo.list_trip_pack_items(b)[0]
    assert repo.update_trip_pack_item(a, item_b.id, {"packed": True}) is None
    assert repo.delete_trip_pack_item(a, item_b.id) is False


def test_delete_trip_removes_bookings_and_items(repo: Repository) -> None:
    trip_id = _trip(repo, ["Passport"])
    repo.add_trip_booking(trip_id, "train", "ICE", None, None, None)
    assert repo.delete_trip(trip_id) is True
    assert repo.get_trip(trip_id) is None
    assert repo.list_trip_bookings(trip_id) == []
    assert repo.list_trip_pack_items(trip_id) == []
    assert repo.delete_trip(trip_id) is False


def test_grafana_trip_views_expose_counts_but_no_names_or_references(
    repo: Repository, session: Session
) -> None:
    sql = (Path(__file__).resolve().parents[2] / "deploy" / "grafana-view.sql").read_text()
    match = re.search(
        r"CREATE OR REPLACE VIEW grafana_trip AS"
        r".*?CREATE OR REPLACE VIEW grafana_trip_booking AS.*?;",
        sql,
        flags=re.DOTALL,
    )
    assert match
    today = datetime.now(UTC).date()
    trip = repo.add_trip(
        "SecretName",
        "SecretPlace",
        today + timedelta(days=5),
        today + timedelta(days=8),
        "SecretNote",
        ["a", "b", "c"],
        T0,
    )
    repo.add_trip_booking(trip.id, "hotel", "SecretTitle", "SECRETREF", T0, "SecretNote2")
    items = repo.list_trip_pack_items(trip.id)
    repo.update_trip_pack_item(trip.id, items[0].id, {"packed": True})
    session.flush()
    session.execute(text(match.group(0)))
    row = session.execute(text("SELECT * FROM grafana_trip")).mappings().one()
    assert (row["status"], row["packed"], row["pack_total"]) == ("upcoming", 1, 3)
    assert set(row) == {"created_at", "start_date", "end_date", "status", "packed", "pack_total"}
    booking = session.execute(text("SELECT * FROM grafana_trip_booking")).mappings().one()
    assert set(booking) == {"kind", "starts_at"} and booking["kind"] == "hotel"
