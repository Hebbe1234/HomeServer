from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.squeeze import Squeeze, get_squeeze
from homeserver.store.repo import Repository

router = APIRouter()

PRESSURE_KEYS = (
    "memory_some_avg10",
    "memory_full_avg10",
    "io_some_avg10",
    "io_full_avg10",
    "swap_total_bytes",
    "swap_used_bytes",
    "mem_available_bytes",
    "claude_processes",
    "claude_rss_bytes",
)


class ContainerOut(BaseModel):
    name: str
    mem_bytes: int
    mem_limit_bytes: int


class LedgerOut(BaseModel):
    build_cache_bytes: int | None
    build_cache_reclaimable_bytes: int | None
    containers: list[ContainerOut]


class TrendDayOut(BaseModel):
    day: str
    swap_pct_max: float | None
    build_cache_bytes: int | None


class VerdictOut(BaseModel):
    kind: str
    name: str
    detail: str
    fix: str
    text: str


class SqueezeOut(BaseModel):
    """Numbers and container names only; no command lines or paths."""

    sampled_at: datetime | None
    pressure: dict[str, float | int | None] | None
    ledger: LedgerOut | None
    trend: list[TrendDayOut]
    verdict: VerdictOut | None

    @classmethod
    def from_result(cls, r: Squeeze) -> "SqueezeOut":
        ledger = r.ledger
        return cls(
            sampled_at=r.sampled_at,
            pressure={k: r.pressure.get(k) for k in PRESSURE_KEYS} if r.pressure else None,
            ledger=LedgerOut(
                build_cache_bytes=ledger.get("build_cache_bytes"),
                build_cache_reclaimable_bytes=ledger.get("build_cache_reclaimable_bytes"),
                containers=[
                    ContainerOut(
                        name=c["name"],
                        mem_bytes=c["mem_bytes"],
                        mem_limit_bytes=c["mem_limit_bytes"],
                    )
                    for c in ledger.get("containers", [])
                ],
            )
            if ledger
            else None,
            trend=[
                TrendDayOut(
                    day=d.day, swap_pct_max=d.swap_pct_max, build_cache_bytes=d.build_cache_bytes
                )
                for d in r.trend
            ],
            verdict=VerdictOut(
                kind=r.verdict.kind,
                name=r.verdict.name,
                detail=r.verdict.detail,
                fix=r.verdict.fix,
                text=r.verdict.text,
            )
            if r.verdict
            else None,
        )


def build_squeeze(repo: Repository, settings: Settings, clock: Clock) -> dict[str, Any]:
    return SqueezeOut.from_result(get_squeeze(repo, settings, clock)).model_dump(mode="json")


@router.get("/squeeze", response_model=SqueezeOut)
def squeeze(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> dict[str, Any]:
    """How squeezed the box is: the newest pressure and Docker numbers, the 7-day swap and build
    cache trend, and `verdict` (the top squeezer with its cheapest fix; null when healthy)."""
    return build_squeeze(repo, request.app.state.settings, request.app.state.clock)
