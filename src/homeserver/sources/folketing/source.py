import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.folketing import category_topics, changed, match, unique_topics
from homeserver.sources.base import Record
from homeserver.sources.folketing.client import Bill, fetch_bills, make_client
from homeserver.store.db import OpenRepo

NAME = "folketing"
FIRST_RUN_DAYS = 30  # how far back the very first poll reads
CURSOR_ID = "poll"

BillFetcher = Callable[[datetime, date], Awaitable[list[Bill]]]


async def _fetch_from_oda(since: datetime, today: date) -> list[Bill]:
    async with make_client() as client:
        return await fetch_bills(client, since, today)


class FolketingSource:
    """The Danish Parliament's bills that touch the owner's topics (Folketinget, oda.ft.dk).

    One poll a day reads the bills updated since the last run, keeps those matching the topic
    list (the setting plus YNAB category names), and stores a `bill` record (latest state) and,
    when the stage or next vote date changed, a `stage_change` record so history is kept. A
    `cursor` record holds the local time the next poll reads from. A failed fetch raises and
    leaves everything stored alone.
    """

    name = NAME

    def __init__(
        self,
        topics: list[str],
        interval_minutes: int,
        max_age_minutes: int,
        open_repo: OpenRepo,
        clock: Clock,
        timezone: str,
        fetcher: BillFetcher = _fetch_from_oda,
    ) -> None:
        self._topics = topics
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._open_repo = open_repo
        self._clock = clock
        self._tz = ZoneInfo(timezone)
        self._fetcher = fetcher

    def _read_state(self) -> tuple[datetime, dict[str, dict[str, object]], list[str]]:
        with self._open_repo() as repo:
            cursor = repo.latest_record(NAME, "cursor")
            previous = {r.external_id: r.payload for r in repo.list_records(NAME, "bill")}
            categories = [
                str(r.payload.get("name", "")) for r in repo.list_records("ynab", "category")
            ]
        since: datetime | None = None
        if cursor is not None:
            try:
                since = datetime.fromisoformat(str(cursor.payload["since"]))
            except (KeyError, ValueError):
                since = None
        if since is None:
            since = self._local_now().replace(tzinfo=None) - timedelta(days=FIRST_RUN_DAYS)
        return since, previous, category_topics(categories)

    def _local_now(self) -> datetime:
        return self._clock.now().astimezone(self._tz)

    async def fetch(self) -> list[Record]:
        now = self._clock.now()
        local_now = self._local_now()
        since, previous, from_budget = await asyncio.to_thread(self._read_state)
        topics = unique_topics([*self._topics, *from_budget])
        bills = await self._fetcher(since, local_now.date())
        records: list[Record] = []
        for bill in bills:
            matched = match(bill, topics)
            if not matched or not changed(previous.get(str(bill.id)), bill):
                continue
            at = bill.updated.replace(tzinfo=self._tz).astimezone(UTC)
            payload = _payload(bill, matched, at)
            records.append(Record(NAME, "bill", str(bill.id), payload, at))
            step_id = (
                f"{bill.id}:{bill.status_id}:{payload['next_vote']}:{bill.updated.isoformat()}"
            )
            records.append(Record(NAME, "stage_change", step_id, payload, at))
        cursor = {"since": local_now.replace(tzinfo=None).isoformat(timespec="seconds")}
        records.append(Record(NAME, "cursor", CURSOR_ID, cursor, now))
        return records


def _payload(bill: Bill, matched: list[str], changed_at: datetime) -> dict[str, object]:
    return {
        "id": bill.id,
        "number": bill.number,
        "title": bill.title,
        "status_id": bill.status_id,
        "status": bill.status,
        "next_vote": bill.next_vote.isoformat() if bill.next_vote else None,
        "matched_topics": matched,
        "vote_conclusion": bill.vote_conclusion,
        "changed_at": changed_at.isoformat(),
    }
