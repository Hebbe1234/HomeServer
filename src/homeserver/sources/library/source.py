import asyncio
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime
from typing import TypeVar

from homeserver.sources.base import Record
from homeserver.sources.library.client import (
    LibraryAuthError,
    LibraryClient,
    LibrarySnapshot,
    RenewOutcome,
)

SNAPSHOT_KIND = "library_snapshot"
_AUTH_STOPPED = "library login failed earlier; restart the hub to retry"

T = TypeVar("T")


class LibrarySource:
    """Stores the current loans and reservations as one snapshot record per fetch.

    Errors are re-raised with the card number and PIN scrubbed and without the original
    traceback, so the credentials cannot reach logs or `last_error`. After a rejected login the
    client is not called again (repeated bad logins could lock the account).
    """

    name = "library"

    def __init__(
        self,
        client: LibraryClient,
        secrets: Sequence[str],
        interval_minutes: int,
        max_age_minutes: int,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._client = client
        self._secrets = [s for s in secrets if s]
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._now = now
        self._auth_failed = False
        # One library session at a time: no double renewal logins, and a scheduled fetch that
        # started before a renewal can never store its older data on top of it.
        self._lock = asyncio.Lock()

    def _scrub(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "***")
        return text

    async def _call(self, call: Callable[[], Awaitable[T]]) -> T:
        """Run one client call behind the auth latch, with secrets scrubbed from errors."""
        if self._auth_failed:
            raise LibraryAuthError(_AUTH_STOPPED)
        try:
            return await call()
        except LibraryAuthError as exc:
            self._auth_failed = True
            raise LibraryAuthError(self._scrub(str(exc))) from None
        except Exception as exc:
            raise RuntimeError(self._scrub(str(exc))) from None

    async def fetch(self) -> list[Record]:
        async with self._lock:
            return self._records(await self._call(self._client.fetch))

    async def renew(self, loan_id: str) -> tuple[RenewOutcome, list[Record]]:
        """Renew one loan; the records are empty when the loans could not be re-read."""
        async with self._lock:
            outcome = await self._call(lambda: self._client.renew(loan_id))
            snapshot = outcome.snapshot
            return outcome, [] if snapshot is None else self._records(snapshot)

    def _records(self, snapshot: LibrarySnapshot) -> list[Record]:
        observed_at = self._now()
        return [
            Record(
                source=self.name,
                kind=SNAPSHOT_KIND,
                external_id=observed_at.isoformat(),
                payload={
                    "loans": [
                        {
                            "id": x.id,
                            "title": x.title,
                            "due": x.due.isoformat(),
                            "loan_date": x.loan_date.isoformat() if x.loan_date else None,
                            "renewable": x.renewable,
                            "renewal_reasons": x.renewal_reasons,
                            "loan_type": x.loan_type,
                            "author": x.author,
                        }
                        for x in snapshot.loans
                    ],
                    "reservations": [
                        {
                            "id": r.id,
                            "title": r.title,
                            "state": r.state,
                            "pickup_by": r.pickup_by.isoformat() if r.pickup_by else None,
                            "number_in_queue": r.number_in_queue,
                            "pickup_branch": r.pickup_branch,
                            "reserved_on": r.reserved_on.isoformat() if r.reserved_on else None,
                        }
                        for r in snapshot.reservations
                    ],
                },
                observed_at=observed_at,
            )
        ]
