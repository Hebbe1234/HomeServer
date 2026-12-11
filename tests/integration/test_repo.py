from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from homeserver.sources.base import Record
from homeserver.store.models import RecordRow
from homeserver.store.repo import Repository

T0 = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


def make_record(payload: dict[str, object], observed_at: datetime = T0) -> Record:
    return Record(
        source="weather",
        kind="current",
        external_id="home",
        payload=payload,
        observed_at=observed_at,
    )


def test_upsert_is_idempotent(session: Session) -> None:
    repo = Repository(session)
    repo.upsert_record(make_record({"temp": 1}))
    repo.upsert_record(make_record({"temp": 2}))

    count = session.scalar(
        select(func.count()).select_from(RecordRow).where(RecordRow.source == "weather")
    )
    assert count == 1
    latest = repo.latest_record("weather", "current")
    assert latest is not None
    assert latest.payload == {"temp": 2}


def test_latest_record_returns_newest_observed_at(session: Session) -> None:
    repo = Repository(session)
    repo.upsert_record(make_record({"temp": 1}, T0))
    newer = Record("weather", "current", "other", {"temp": 9}, T0 + timedelta(hours=1))
    repo.upsert_record(newer)

    latest = repo.latest_record("weather", "current")
    assert latest == newer
    assert repo.latest_record("weather", "missing") is None


def test_latest_record_ignores_insert_order(session: Session) -> None:
    repo = Repository(session)
    newer = Record("weather", "current", "newer", {"temp": 9}, T0 + timedelta(hours=1))
    repo.upsert_record(newer)
    repo.upsert_record(Record("weather", "current", "older", {"temp": 1}, T0))

    assert repo.latest_record("weather", "current") == newer


def test_mark_error_keeps_last_success(session: Session) -> None:
    repo = Repository(session)
    assert repo.get_status("weather") is None

    repo.mark_success("weather", T0)
    later = T0 + timedelta(minutes=15)
    repo.mark_error("weather", later, "boom")

    status = repo.get_status("weather")
    assert status is not None
    assert status.last_success == T0
    assert status.last_error == "boom"
    assert status.last_attempt == later


def test_mark_success_clears_error(session: Session) -> None:
    repo = Repository(session)
    repo.mark_error("weather", T0, "boom")
    repo.mark_success("weather", T0 + timedelta(minutes=1))

    status = repo.get_status("weather")
    assert status is not None
    assert status.last_error is None


def test_ping(session: Session) -> None:
    assert Repository(session).ping() is True


def test_oauth_token_missing_returns_none(session: Session) -> None:
    assert Repository(session).get_oauth_token("google") is None


def test_oauth_token_set_get_and_overwrite(session: Session) -> None:
    repo = Repository(session)
    repo.set_oauth_token("google", "refresh-1", "calendar.readonly", T0)
    first = repo.get_oauth_token("google")
    assert first is not None
    assert (first.provider, first.refresh_token, first.scope, first.updated_at) == (
        "google",
        "refresh-1",
        "calendar.readonly",
        T0,
    )

    later = T0 + timedelta(hours=1)
    repo.set_oauth_token("google", "refresh-2", "calendar.events.readonly", later)
    second = repo.get_oauth_token("google")
    assert second is not None
    assert (second.refresh_token, second.scope, second.updated_at) == (
        "refresh-2",
        "calendar.events.readonly",
        later,
    )
    assert repo.get_oauth_token("other") is None


def test_oauth_token_repr_hides_secret(session: Session) -> None:
    repo = Repository(session)
    repo.set_oauth_token("google", "super-secret-value", "s", T0)
    token = repo.get_oauth_token("google")
    assert token is not None
    assert "super-secret-value" not in repr(token)


def test_list_records_filters_and_orders(session: Session) -> None:
    repo = Repository(session)
    for i in range(3):
        repo.upsert_record(
            Record("todoist", "task_snapshot", f"s{i}", {"i": i}, T0 + timedelta(hours=i))
        )
    repo.upsert_record(Record("todoist", "other", "o", {}, T0 + timedelta(hours=1)))
    repo.upsert_record(Record("weather", "task_snapshot", "w", {}, T0 + timedelta(hours=1)))

    everything = repo.list_records("todoist", "task_snapshot")
    assert [r.external_id for r in everything] == ["s0", "s1", "s2"]
    since = repo.list_records("todoist", "task_snapshot", since=T0 + timedelta(hours=1))
    assert [r.external_id for r in since] == ["s1", "s2"]
    assert repo.list_records("todoist", "missing") == []


def test_list_records_between_is_half_open_and_ordered(session: Session) -> None:
    repo = Repository(session)
    base = datetime(2026, 11, 22, 0, 0, tzinfo=UTC)
    for h in (2, 0, 1, 3):
        at = base + timedelta(hours=h)
        repo.upsert_record(Record("electricity", "spot_price", str(h), {"v": h}, at))
    repo.upsert_record(Record("electricity", "other", "x", {}, base + timedelta(hours=1)))
    session.flush()

    rows = repo.list_records_between(
        "electricity", "spot_price", base + timedelta(hours=1), base + timedelta(hours=3)
    )

    assert [r.external_id for r in rows] == ["1", "2"]


def test_device_labels_start_empty_and_upsert_by_lower_case_mac(session: Session) -> None:
    repo = Repository(session)
    assert repo.list_device_labels() == {}

    repo.set_device_label("02:00:00:AA:00:01", " Kitchen tablet ", True, T0)
    repo.set_device_label("02:00:00:aa:00:01", None, False, T0)

    labels = repo.list_device_labels()
    assert list(labels) == ["02:00:00:aa:00:01"]
    assert labels["02:00:00:aa:00:01"].name is None and labels["02:00:00:aa:00:01"].known is False


def test_re_saving_a_record_keeps_when_it_was_first_seen(session: Session) -> None:
    repo = Repository(session)
    later = T0 + timedelta(days=2)
    repo.upsert_record(make_record({"temp": 1}, T0))
    repo.upsert_record(make_record({"temp": 2}, later))
    session.flush()

    row = session.scalars(select(RecordRow).where(RecordRow.source == "weather")).one()
    assert row.observed_at == later
    assert row.first_seen_at == T0
    # Only the first sighting counts as new, however often it is re-saved.
    assert repo.count_records_by_kind(T0 - timedelta(hours=1), later) == [("weather", "current", 1)]
    assert repo.count_records_by_kind(T0 + timedelta(hours=1), later) == []
