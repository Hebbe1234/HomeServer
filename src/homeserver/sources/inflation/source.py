from datetime import UTC, datetime

import httpx

from homeserver.sources.base import Record
from homeserver.sources.inflation.client import ATTRIBUTION, TIMEOUT_SECONDS, fetch_prices


class InflationSource:
    """Monthly consumer price index per mapped commodity group (Statistics Denmark, PRIS01).

    `category_map` maps a YNAB category group to a PRIS01 commodity-group code. An empty map
    stores nothing and makes no request. One record per code and month (idempotent upserts);
    the attribution line is stored in each record.
    """

    name = "inflation"

    def __init__(
        self, category_map: dict[str, str], interval_minutes: int, max_age_minutes: int
    ) -> None:
        self.category_map = category_map
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes

    async def fetch(self) -> list[Record]:
        if not self.category_map:
            return []
        groups: dict[str, list[str]] = {}
        for group, code in self.category_map.items():
            groups.setdefault(code, []).append(group)
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            points = await fetch_prices(client, list(groups))
        records: list[Record] = []
        for p in points:
            if p.code not in groups:
                continue
            period = f"{p.year:04d}-{p.month:02d}"
            for group in groups[p.code]:
                records.append(
                    Record(
                        source=self.name,
                        kind="pris",
                        external_id=f"{group}:{period}"
                        if len(groups[p.code]) > 1
                        else f"{p.code}:{period}",
                        payload={
                            "group": group,
                            "code": p.code,
                            "label": p.label,
                            "period": period,
                            "index": p.index,
                            "yoy_pct": p.yoy_pct,
                            "attribution": ATTRIBUTION,
                        },
                        observed_at=datetime(p.year, p.month, 1, tzinfo=UTC),
                    )
                )
        return records
