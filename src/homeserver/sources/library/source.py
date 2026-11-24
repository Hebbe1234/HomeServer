from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from homeserver.sources.base import Record
from homeserver.sources.library.client import LibraryAuthError, LibraryClient

SNAPSHOT_KIND = "library_snapshot"
_AUTH_STOPPED = "library login failed earlier; restart the hub to retry"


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

    def _scrub(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "***")
        return text

    async def fetch(self) -> list[Record]:
        if self._auth_failed:
            raise LibraryAuthError(_AUTH_STOPPED)
        try:
            snapshot = await self._client.fetch()
        except LibraryAuthError as exc:
            self._auth_failed = True
            raise LibraryAuthError(self._scrub(str(exc))) from None
        except Exception as exc:
            raise RuntimeError(self._scrub(str(exc))) from None
        observed_at = self._now()
        return [
            Record(
                source=self.name,
                kind=SNAPSHOT_KIND,
                external_id=observed_at.isoformat(),
                payload={
                    "loans": [
                        {"id": x.id, "title": x.title, "due": x.due.isoformat()}
                        for x in snapshot.loans
                    ],
                    "reservations": [
                        {
                            "id": r.id,
                            "title": r.title,
                            "state": r.state,
                            "pickup_by": r.pickup_by.isoformat() if r.pickup_by else None,
                        }
                        for r in snapshot.reservations
                    ],
                },
                observed_at=observed_at,
            )
        ]
