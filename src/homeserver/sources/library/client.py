from dataclasses import dataclass, field
from datetime import date
from typing import Protocol


@dataclass(frozen=True)
class Loan:
    id: str
    title: str
    due: date
    loan_date: date | None = None
    renewable: bool | None = None
    renewal_reasons: list[str] | None = None
    loan_type: str | None = None  # "loan" or "interlibrary"
    author: str | None = None


@dataclass(frozen=True)
class Reservation:
    id: str
    title: str
    state: str  # "ready" or "waiting"
    pickup_by: date | None
    number_in_queue: int | None = None
    pickup_branch: str | None = None
    reserved_on: date | None = None


@dataclass(frozen=True)
class LibrarySnapshot:
    loans: list[Loan] = field(default_factory=list)
    reservations: list[Reservation] = field(default_factory=list)


@dataclass(frozen=True)
class RenewOutcome:
    """The library's answer to one renewal."""

    statuses: list[str]  # "renewed" or "denied..."
    due: date | None  # the due date after the attempt
    snapshot: LibrarySnapshot | None  # None when re-reading after the renewal failed


class LibraryAuthError(Exception):
    """The library login was rejected."""


class LibraryClient(Protocol):
    async def fetch(self) -> LibrarySnapshot: ...

    async def renew(self, loan_id: str) -> RenewOutcome: ...


class FakeLibraryClient:
    """In-memory client for tests and for running without credentials."""

    def __init__(
        self, snapshot: LibrarySnapshot | None = None, error: Exception | None = None
    ) -> None:
        self._snapshot = snapshot if snapshot is not None else LibrarySnapshot()
        self._error = error
        self.calls = 0
        self.renewed: list[str] = []
        self.outcome = RenewOutcome(["renewed"], None, self._snapshot)

    async def fetch(self) -> LibrarySnapshot:
        self.calls += 1
        if self._error is not None:
            raise self._error
        return self._snapshot

    async def renew(self, loan_id: str) -> RenewOutcome:
        self.calls += 1
        if self._error is not None:
            raise self._error
        self.renewed.append(loan_id)
        return self.outcome
