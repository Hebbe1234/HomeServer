from dataclasses import dataclass, field
from datetime import date
from typing import Protocol


@dataclass(frozen=True)
class Loan:
    id: str
    title: str
    due: date


@dataclass(frozen=True)
class Reservation:
    id: str
    title: str
    state: str  # "ready" or "waiting"
    pickup_by: date | None


@dataclass(frozen=True)
class LibrarySnapshot:
    loans: list[Loan] = field(default_factory=list)
    reservations: list[Reservation] = field(default_factory=list)


class LibraryAuthError(Exception):
    """The library login was rejected."""


class LibraryClient(Protocol):
    async def fetch(self) -> LibrarySnapshot: ...


class FakeLibraryClient:
    """In-memory client for tests and for running without credentials."""

    def __init__(
        self, snapshot: LibrarySnapshot | None = None, error: Exception | None = None
    ) -> None:
        self._snapshot = snapshot if snapshot is not None else LibrarySnapshot()
        self._error = error
        self.calls = 0

    async def fetch(self) -> LibrarySnapshot:
        self.calls += 1
        if self._error is not None:
            raise self._error
        return self._snapshot
