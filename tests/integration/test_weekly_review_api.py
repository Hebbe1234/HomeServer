from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.errata import record_claim
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.models import ClaimRow, NoveltySnapshotRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.price_seed import seed_price_plans

NOW = datetime(2026, 11, 25, 10, 0, tzinfo=UTC)  # Wednesday; last full week starts 2026-11-16


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


async def get(app: FastAPI, params: dict[str, str] | None = None) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/weekly-review", params=params)


async def test_empty_review_defaults_to_last_full_week(app: FastAPI) -> None:
    response = await get(app)

    assert response.status_code == 200
    body = response.json()
    assert body["week_start"] == "2026-11-16"
    assert body["week_end"] == "2026-11-22"
    assert body["sections"] == {}
    assert "garmin" in body["sources_missing"]


async def test_review_with_data_and_explicit_week(app: FastAPI, session: Session) -> None:
    Repository(session).upsert_record(
        Record(
            "garmin",
            "activity",
            "a1",
            {"distance_m": 5000, "duration_s": 1800},
            datetime(2026, 11, 17, 8, 0, tzinfo=UTC),
        )
    )

    body = (await get(app, {"week_start": "2026-11-16"})).json()

    count = body["sections"]["activities"]["count"]
    assert count == {"this_week": 1.0, "previous_week": 0.0, "delta": 1.0}


@pytest.mark.parametrize("value", ["nonsense", "2026-11-17", "2030-01-07"])
async def test_invalid_week_start_is_422(app: FastAPI, value: str) -> None:
    response = await get(app, {"week_start": value})

    assert response.status_code == 422


async def test_review_has_triage_line_from_triage_actions(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    for i, action in enumerate(["reschedule", "bury", "bury", "complete"]):
        at = datetime(2026, 11, 18, 16, i, tzinfo=UTC)
        payload = {"task_id": f"t{i}", "action": action, "from": None, "to": None}
        repo.upsert_record(Record("todoist", "triage_action", f"t{i}@{at}@{action}", payload, at))
    session.commit()

    body = (await get(app)).json()

    assert body["triage_line"] == "triaged 4 tasks, 2 buried"


async def test_review_triage_line_is_null_without_actions(app: FastAPI) -> None:
    assert (await get(app)).json()["triage_line"] is None


async def test_review_has_third_time_line_from_stop_card_answers(
    app: FastAPI, session: Session
) -> None:
    repo = Repository(session)
    for i, action in enumerate(["shrink", "drop", "wait", "move_anyway", "move_anyway"]):
        at = datetime(2026, 11, 18, 16, i, tzinfo=UTC)
        payload = {"task_id": f"s{i}", "action": action, "from": None, "to": None}
        repo.upsert_record(Record("todoist", "triage_action", f"s{i}@{at}@{action}", payload, at))
    session.commit()

    body = (await get(app)).json()

    assert body["third_time_line"] == (
        "Tredje gang: 5 kort, 1 gjort mindre, 1 sluppet, 2 flyttet alligevel"
    )


async def test_review_third_time_line_is_null_without_stop_cards(app: FastAPI) -> None:
    assert (await get(app)).json()["third_time_line"] is None


async def test_review_lists_unprocessed_inbox_items_older_than_a_day(
    app: FastAPI, session: Session
) -> None:
    repo = Repository(session)
    old = repo.add_capture(
        kind="link", text=None, url="https://example.com/a", app=None, at=NOW - timedelta(days=3)
    )
    repo.add_capture(kind="text", text="fresh", url=None, app=None, at=NOW - timedelta(hours=2))
    done = repo.add_capture(
        kind="text", text="done", url=None, app=None, at=NOW - timedelta(days=4)
    )
    repo.set_capture_status(done.id, "dismissed")
    session.commit()

    body = (await get(app)).json()

    assert body["inbox_total"] == 1
    (item,) = body["inbox"]
    assert item["id"] == old.id and item["url"] == "https://example.com/a"
    assert item["age_days"] == 3


async def test_review_inbox_is_empty_without_old_items(app: FastAPI) -> None:
    body = (await get(app)).json()

    assert body["inbox"] == [] and body["inbox_total"] == 0


def _seed_nature(session: Session, fetched: datetime) -> None:
    repo = Repository(session)
    repo.upsert_record(
        Record(
            "nature",
            "species_week",
            "Grus grus-2026-W47",
            {"species": "Grus grus", "week": "2026-W47", "count": 4, "nearest_km": 6.0},
            datetime(2026, 11, 16, tzinfo=UTC),
        )
    )
    repo.upsert_record(
        Record(
            "nature",
            "species_week_baseline",
            "Grus grus-2025-W47",
            {"species": "Grus grus", "year": 2025, "week": 47, "count": 3},
            datetime(2025, 11, 17, tzinfo=UTC),
        )
    )
    repo.mark_success("nature", fetched)


async def test_review_has_nature_line_on_sunday_data(app: FastAPI, session: Session) -> None:
    _seed_nature(session, NOW)

    body = (await get(app)).json()

    assert body["nature_line"] == "First Grus grus of the season: 4 logged, nearest 6 km away"


async def test_review_nature_line_is_null_when_the_source_is_stale(
    app: FastAPI, session: Session
) -> None:
    _seed_nature(session, NOW - timedelta(days=15))

    assert (await get(app)).json()["nature_line"] is None


def _seed_claim(session: Session, day: date, outcome: str) -> None:
    record_claim(session, "sky_tonight", day, {}, "cloud_cover", NOW)
    row = session.query(ClaimRow).filter_by(subject_date=day).one()
    row.outcome, row.detail = outcome, "claimed 10 % cloud, actual 80 %"


async def test_review_errata_line_only_with_a_miss(app: FastAPI, session: Session) -> None:
    _seed_claim(session, date(2026, 11, 17), "hit")
    assert (await get(app)).json()["errata_line"] is None
    _seed_claim(session, date(2026, 11, 18), "miss")
    line = (await get(app)).json()["errata_line"]
    assert line == "1 claim wrong this week: sky: claimed 10 % cloud, actual 80 %"


def _seed_novelty(session: Session, week_start: date) -> None:
    session.add(
        NoveltySnapshotRow(week_start=week_start, domain="films", index=0.5, new=2, distinct=4)
    )
    session.flush()


async def test_review_has_novelty_line_when_snapshots_exist(app: FastAPI, session: Session) -> None:
    _seed_novelty(session, date(2026, 11, 16))  # the review week

    body = (await get(app)).json()

    assert body["novelty_line"] == (
        "Novelty index 0.50 (1 is all new); stalest: 2 of 4 films were new in the last 30 days"
    )


async def test_review_novelty_line_is_null_without_snapshots(app: FastAPI) -> None:
    assert (await get(app)).json()["novelty_line"] is None


async def test_review_margin_line_uses_stored_week_history(app: FastAPI, session: Session) -> None:
    at = datetime(2026, 11, 17, 9, 0, tzinfo=UTC)
    event = {"id": "h1", "summary": "Workshop", "start": at.isoformat(), "all_day": False}
    event["end"] = (at + timedelta(hours=2)).isoformat()
    Repository(session).upsert_record(Record("gcal", "event_history", "h1", event, at))
    session.flush()

    body = (await get(app)).json()

    # 7 x 14 h waking, minus 5 weekday commute blocks of 3 h and the 2 h workshop
    assert body["margin_line"] == "Last week had 81 free hours"


async def test_review_margin_line_is_null_without_history(app: FastAPI) -> None:
    assert (await get(app)).json()["margin_line"] is None


async def test_review_wish_line_from_wish_log(app: FastAPI, session: Session) -> None:
    assert (await get(app)).json()["wish_line"] is None
    repo = Repository(session)
    for days in (1, 2):
        repo.add_wish_event(NOW - timedelta(days=days), "tool", "get_x", "empty", 5, None)
    session.flush()

    assert (await get(app)).json()["wish_line"] == "Asked but missing: get_x (2)"


async def test_review_saved_line_counts_drops_and_hides_at_zero(
    app: FastAPI, session: Session
) -> None:
    assert (await get(app)).json()["saved_line"] is None
    repo = Repository(session)
    added = NOW - timedelta(days=30)
    in_week = repo.add_cooling_item("In", 1099, None, added, 14)
    earlier = repo.add_cooling_item("Earlier", 1301, None, added, 14)
    bought = repo.add_cooling_item("Bought", 5000, None, added, 14)
    repo.set_cooling_outcome(in_week.id, "drop", datetime(2026, 11, 18, 9, 0, tzinfo=UTC))
    repo.set_cooling_outcome(earlier.id, "drop", datetime(2026, 11, 5, 9, 0, tzinfo=UTC))
    repo.set_cooling_outcome(bought.id, "buy", datetime(2026, 11, 18, 9, 0, tzinfo=UTC))
    session.flush()

    assert (await get(app)).json()["saved_line"] == (
        "Saved by waiting: 1.099 kr this week, 2.400 kr in total"
    )


async def test_review_plans_line_needs_a_price_tag(app: FastAPI, session: Session) -> None:
    assert (await get(app)).json()["plans_line"] is None

    seed_price_plans(Repository(session), NOW)
    session.flush()

    assert (await get(app)).json()["plans_line"] == "Plans ~300 kr, Eating out has 600 left"


def _answer_purchases(session: Session, answers: list[tuple[str, str, str]]) -> None:
    repo = Repository(session)
    for tid, category, verdict in answers:
        repo.upsert_record(
            Record(
                "ynab",
                "transaction",
                tid,
                {"id": tid, "date": "2026-09-01", "amount": -800.0, "category_name": category},
                NOW,
            )
        )
        repo.set_purchase_verdict(tid, verdict, NOW)
    session.flush()


async def test_review_worth_it_mirror_needs_five_verdicts_and_the_first_review_of_a_month(
    app: FastAPI, session: Session
) -> None:
    first = {"week_start": "2026-10-26"}  # its Sunday is 1 November
    answers = [
        ("a", "Electronics", "yes"),
        ("b", "Electronics", "no"),
        ("c", "Electronics", "meh"),
        ("d", "Electronics", "no"),
    ]
    _answer_purchases(session, answers)
    assert (await get(app, first)).json()["worth_it_lines"] == []

    _answer_purchases(session, [("e", "Hobbies", "yes")])

    assert (await get(app, first)).json()["worth_it_lines"] == [
        "Electronics: 1 of 4 worth it",
        "Hobbies: 1 of 1 worth it",
    ]
    assert (await get(app, {"week_start": "2026-11-16"})).json()["worth_it_lines"] == []


async def test_review_has_almanac_lines_as_a_list(app: FastAPI) -> None:
    body = (await get(app, {"week_start": "2026-11-16"})).json()
    assert isinstance(body["almanac_lines"], list)


def _company(session: Session, counts: list[int], taken: list[date]) -> None:
    from homeserver.store.models import CompanyDayRow, CompanyWeekRow

    Repository(session).upsert_record(
        Record(
            "network",
            "presence_change",
            "m@1",
            {"mac": "aa:00", "online": True},
            datetime(2026, 11, 1, 18, 0, tzinfo=UTC),
        )
    )
    last = date(2026, 11, 16)
    for i, c in enumerate(reversed(counts)):
        session.add(
            CompanyWeekRow(
                week_start=last - timedelta(weeks=i),
                evenings_with_company=c,
                shared_meals=0,
                visit_hours=0.0,
                guest_devices=0,
            )
        )
    for d in taken:
        session.add(
            CompanyDayRow(
                day=d,
                evening_with_company=True,
                shared_meals=0,
                visit_minutes=120,
                guest_hashes=["deadbeefdeadbeef"],
            )
        )
    session.commit()


async def test_review_hides_company_without_data_or_history(app: FastAPI, session: Session) -> None:
    body = (await get(app, {"week_start": "2026-11-16"})).json()
    assert body["company_line"] is None and body["company_nudge"] is None
    _company(session, [2, 3], [])
    body = (await get(app, {"week_start": "2026-11-16"})).json()
    assert body["company_line"] is None


async def test_review_company_line_and_nudge_without_guest_identities(
    app: FastAPI, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homeserver.circle import CircleEntry

    entries = [
        CircleEntry("Ida", date(2026, 11, 1), 21.0, 1.2, 4, None, None),
        CircleEntry("Mads", date(2026, 9, 1), 30.0, 3.0, 4, None, None),
    ]
    monkeypatch.setattr("homeserver.company_review.get_circle", lambda *a, **k: entries)
    _company(session, [3, 3, 3, 3, 3, 1, 1, 1], [date(2026, 11, 20)])

    body = (await get(app, {"week_start": "2026-11-16"})).json()

    assert body["company_line"] == (
        "1 evening with company this week, your 8-week median is 3; "
        "Thursday and Saturday stayed empty."
    )
    assert body["company_nudge"] == (
        "Quiet stretch: 3 weeks in a row with less company than your median. "
        "Mads was last seen 12 weeks ago."
    )
    assert "deadbeef" not in str(body) and "aa:00" not in str(body)


async def test_review_company_nudge_waits_out_the_cooldown(
    app: FastAPI, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("homeserver.company_review.get_circle", lambda *a, **k: [])
    _company(session, [3, 3, 3, 3, 1, 1, 1, 1], [])

    body = (await get(app, {"week_start": "2026-11-16"})).json()

    assert body["company_line"] is not None
    assert body["company_nudge"] is None


async def test_review_lists_dying_series_candidates_and_hides_answered(
    app: FastAPI, session: Session
) -> None:
    from homeserver.dead_series_admin import take_snapshot

    repo = Repository(session)
    assert (await get(app, {})).json()["dead_series"] == []
    for i, status in enumerate(["confirmed", "cancelled", "confirmed", "cancelled", "cancelled"]):
        start = NOW - timedelta(days=3 + 7 * (4 - i))
        repo.upsert_record(
            Record(
                "gcal",
                "series_instance",
                f"gym-{i}",
                {
                    "series_id": "gym",
                    "original_start": start.isoformat(),
                    "status": status,
                    "summary": "Thursday Gym",
                },
                start,
            )
        )
    take_snapshot(repo, NOW)
    session.flush()
    [row] = (await get(app, {})).json()["dead_series"]
    assert row["series_id"] == "gym" and row["name"] == "Thursday Gym"
    assert row["evidence"].startswith("Thursday Gym: 3 of the last 5")
    repo.set_series_answer("gym", "keep", NOW)
    session.flush()
    assert (await get(app, {})).json()["dead_series"] == []


def _lump_tx(session: Session, d: str, amount: float, cat: str) -> None:
    payload = {
        "id": f"{d}-{cat}",
        "date": d,
        "amount": amount,
        "category_id": cat,
        "category_name": cat,
        "deleted": False,
        "splits": [],
    }
    Repository(session).upsert_record(Record("ynab", "transaction", f"{d}-{cat}", payload, NOW))


def _lumpy_history(session: Session, lumpy: bool) -> None:
    y, m = 2025, 1
    while (y, m) <= (2026, 11):
        _lump_tx(session, f"{y}-{m:02d}-01", -9500, "Rent")
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    if lumpy:
        _lump_tx(session, "2025-03-12", -2400, "Insurance")
        _lump_tx(session, "2026-03-10", -2520, "Insurance")
    session.flush()


async def test_review_has_a_lumps_line_for_a_lumpy_history(app: FastAPI, session: Session) -> None:
    _lumpy_history(session, lumpy=True)

    body = (await get(app, {"week_start": "2026-11-16"})).json()

    assert body["lumps_line"] == (
        "Næste store udgiftsmåned: marts ca. 2 520 kr (Insurance); læg ca. 630 kr/md til side"
    )


async def test_review_has_no_lumps_line_for_a_flat_history(app: FastAPI, session: Session) -> None:
    _lumpy_history(session, lumpy=False)

    body = (await get(app, {"week_start": "2026-11-16"})).json()

    assert body["lumps_line"] is None


async def test_review_names_the_top_squeezer(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    for h in range(8):
        at = NOW - timedelta(hours=h)
        payload = {"swap_total_bytes": 4_000_000_000, "swap_used_bytes": 3_800_000_000}
        repo.upsert_record(Record("squeeze", "pressure", at.isoformat(), payload, at))
    session.flush()

    body = (await get(app, {"week_start": "2026-11-16"})).json()

    assert body["squeeze_line"].startswith("Top squeezer: swap above 80% for 6 h")
    assert "cheapest fix" in body["squeeze_line"]


async def test_review_has_no_squeeze_line_on_a_healthy_box(app: FastAPI) -> None:
    body = (await get(app, {"week_start": "2026-11-16"})).json()

    assert body["squeeze_line"] is None


def _bill(session: Session, bill_id: int, title: str, day: datetime) -> None:
    payload = {
        "id": bill_id,
        "number": f"L {bill_id}",
        "title": title,
        "status": "Fremsat",
        "status_id": 12,
        "next_vote": "2026-12-02",
        "matched_topics": ["elafgift"],
        "changed_at": day.isoformat(),
    }
    repo = Repository(session)
    repo.upsert_record(Record("folketing", "bill", str(bill_id), payload, day))


async def test_review_has_no_folketing_line_without_changed_bills(
    app: FastAPI, session: Session
) -> None:
    _bill(session, 1, "Gammelt forslag", datetime(2026, 11, 2, tzinfo=UTC))  # before the week

    assert (await get(app)).json()["folketing_line"] is None


async def test_review_folketing_line_for_one_bill(app: FastAPI, session: Session) -> None:
    _bill(session, 1, "Lov om elafgift", datetime(2026, 11, 18, tzinfo=UTC))

    body = (await get(app)).json()

    assert body["folketing_line"] == (
        "Folketinget: 1 sag rører dine emner, Lov om elafgift er i Fremsat, "
        "næste afstemning 2026-12-02"
    )


async def test_review_folketing_line_names_two_of_three(app: FastAPI, session: Session) -> None:
    for i, day in enumerate((17, 18, 19)):
        _bill(session, i + 1, f"Forslag {i + 1}", datetime(2026, 11, day, tzinfo=UTC))

    line = (await get(app)).json()["folketing_line"]

    assert line.startswith("Folketinget: 3 sager rører dine emner, Forslag 3 er i Fremsat")
    assert "Forslag 2" in line and "Forslag 1" not in line
    assert line.endswith("(+1 flere)")


async def test_review_subscription_lines_first_review_of_a_month_only(
    app: FastAPI, session: Session
) -> None:
    first = {"week_start": "2026-10-26"}  # its Sunday is 1 November
    assert (await get(app, first)).json()["subscription_lines"] == []

    repo = Repository(session)
    base = {"cadence": "monthly", "last_charge": "2026-10-28", "next_charge": "2026-11-28"}
    rise = [
        {"since": "2026-01-01", "amount": 129.0, "previous": None},
        {"since": "2026-10-20", "amount": 149.0, "previous": 129.0},
    ]
    flat = [{"since": "2026-01-01", "amount": 99.0, "previous": None}]
    for payee, amount, hist in [("Netflix", 149.0, rise), ("Letterboxd Pro", 99.0, flat)]:
        payload = {**base, "payee": payee, "amount": amount, "price_history": hist}
        repo.upsert_record(Record("ynab", "subscription", payee.casefold(), payload, NOW))
    repo.upsert_record(
        Record("letterboxd", "film_watch", "w1", {"title": "X"}, NOW - timedelta(days=90))
    )
    session.flush()

    assert (await get(app, first)).json()["subscription_lines"] == [
        "Netflix: 129 -> 149 kr monthly",
        "Letterboxd Pro: 99 kr monthly, not used in 90 days",
    ]
    assert (await get(app, {"week_start": "2026-11-16"})).json()["subscription_lines"] == []
