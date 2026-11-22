from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class Record:
    """One observation from a source. `observed_at` is timezone-aware UTC."""

    source: str
    kind: str
    external_id: str
    payload: dict[str, Any]
    observed_at: datetime


@dataclass(frozen=True)
class SourceStatus:
    """Health of a source's fetches. Datetimes are timezone-aware UTC."""

    source: str
    last_success: datetime | None
    last_error: str | None
    last_attempt: datetime | None
