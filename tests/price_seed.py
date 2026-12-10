"""Stored data for the price tag line tests: three earlier dinners with spend, one coming one."""

from datetime import datetime, timedelta

from homeserver.sources.base import Record
from homeserver.store.repo import Repository


def _dinner(id_: str, day: datetime) -> dict[str, object]:
    return {
        "id": id_,
        "summary": "Dinner out",
        "start": day.isoformat(),
        "end": (day + timedelta(hours=3)).isoformat(),
        "all_day": False,
    }


def seed_price_plans(repo: Repository, now: datetime, with_events: bool = True) -> None:
    """Spend 200, 300 and 480 on the earlier dinners (median 300); one dinner in two days.

    Eating out has 600 left in the current month; Rent is not discretionary.
    """
    spend = [200.0, 300.0, 480.0]
    for i, amount in enumerate(spend):
        day = (now - timedelta(days=90 - 30 * i)).replace(hour=18, minute=0)
        repo.upsert_record(Record("gcal", "event_history", f"h{i}", _dinner(f"h{i}", day), now))
        payload = {
            "id": f"t{i}",
            "date": day.date().isoformat(),
            "amount": -amount,
            "category_id": "c1",
            "category_name": "Eating out",
            "deleted": False,
            "splits": [],
        }
        repo.upsert_record(Record("ynab", "transaction", f"t{i}", payload, now))
    month = now.replace(day=1).date().isoformat()
    for cid, name, balance in (("c1", "Eating out", 600.0), ("c2", "Rent", 9999.0)):
        cat = {"id": cid, "group": "G", "name": name, "balance": balance, "month": month}
        repo.upsert_record(Record("ynab", "category", f"{month}:{cid}", cat, now))
    if with_events:
        upcoming = _dinner("n1", (now + timedelta(days=2)).replace(hour=18, minute=0))
        repo.upsert_record(Record("gcal", "event_snapshot", "snap", {"events": [upcoming]}, now))
