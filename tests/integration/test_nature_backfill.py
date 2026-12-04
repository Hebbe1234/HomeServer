from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from homeserver.sources.nature.backfill import BASELINE_KIND, backfill, week_range
from homeserver.sources.nature.client import Occurrence
from homeserver.store.models import RecordRow
from homeserver.store.repo import Repository

TODAY = date(2026, 11, 30)  # ISO week 49


def _opener(session: Session):
    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    return open_repo


class FakeGbif:
    def __init__(self) -> None:
        self.calls: list[tuple[date, date]] = []

    async def __call__(self, start: date, end: date) -> list[Occurrence]:
        self.calls.append((start, end))
        if start.isocalendar().week != 48:
            return []
        return [
            Occurrence(1, "Grus grus", 57.0, 9.9, start),
            Occurrence(2, "Grus grus", 57.0, 9.9, end),
            Occurrence(3, "Parus major", 57.0, 9.9, start),
        ]


def test_week_range_is_around_now_and_clamped() -> None:
    assert week_range(TODAY) == (39, 51)
    assert week_range(date(2026, 1, 5)) == (1, 4)
    assert week_range(date(2026, 12, 28)) == (43, 52)


async def _no_sleep(_: float) -> None:
    return None


async def test_backfill_is_idempotent_and_spaced(session: Session) -> None:
    pauses: list[float] = []

    async def sleep(seconds: float) -> None:
        pauses.append(seconds)

    fake = FakeGbif()
    for _ in range(2):
        stored = await backfill(
            _opener(session), fake, TODAY, years=3, weeks=(48, 49), pause_seconds=0.5, sleep=sleep
        )
        assert stored == 6  # 3 years x week 48 x 2 species

    rows = session.scalars(select(RecordRow).where(RecordRow.kind == BASELINE_KIND)).all()
    assert len(rows) == 6
    by_id = {r.external_id: r.payload for r in rows}
    assert by_id["Grus grus-2025-W48"] == {
        "species": "Grus grus",
        "year": 2025,
        "week": 48,
        "count": 2,
    }
    assert {r.payload["year"] for r in rows} == {2023, 2024, 2025}
    # 3 years x 2 weeks = 6 requests per run, never the current year, one pause between requests
    assert len(fake.calls) == 12
    assert fake.calls[0] == (date(2023, 11, 27), date(2023, 12, 3))
    assert pauses == [0.5] * 10  # five between the six requests of each of the two runs
