from homeserver.sources.base import Record


class CheckinSource:
    """Manual input: the hub never fetches it. It exists so the check-ins show up in the source
    status, where it is never stale (last_success is the time of the last answer)."""

    name = "checkin"
    manual = True
    interval_minutes = 1440
    max_age_minutes = 1440

    async def fetch(self) -> list[Record]:
        return []
