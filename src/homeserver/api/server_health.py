from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.data_diet import DataDiet, get_data_diet
from homeserver.queries import ServerHealthResult, get_server_health
from homeserver.runway import RunwayItem, is_urgent, runway
from homeserver.sources.base import SourceRegistry
from homeserver.store.repo import Repository

router = APIRouter()


class ProblemOut(BaseModel):
    check: str
    level: Literal["warn", "critical"]
    message: str


class RunwayItemOut(BaseModel):
    name: str
    days_left: float | None
    renew_hint: str
    reason: str | None
    urgent: bool

    @classmethod
    def from_item(cls, item: RunwayItem) -> "RunwayItemOut":
        return cls(
            name=item.name,
            days_left=item.days_left,
            renew_hint=item.renew_hint,
            reason=item.reason,
            urgent=is_urgent(item),
        )


class HeavyOut(BaseModel):
    kind: str
    name: str
    bytes_per_day: float
    rows_per_day: float


class DataDietOut(BaseModel):
    enough_data: bool
    message: str
    samples: int
    db_bytes: int | None
    db_bytes_per_day: float | None
    horizon_days: int
    horizon_month: str | None
    db_bytes_at_horizon: int | None
    band_low: int | None
    band_high: int | None
    backup_bytes_at_horizon: int | None
    restore_minutes_now: float | None
    restore_minutes_at_horizon: float | None
    days_to_restore_alert: float | None
    heaviest: list[HeavyOut]

    @classmethod
    def from_result(cls, d: DataDiet) -> "DataDietOut":
        return cls(
            **{k: v for k, v in vars(d).items() if k != "heaviest"},
            heaviest=[HeavyOut(**vars(h)) for h in d.heaviest],
        )


class ServerHealth(BaseModel):
    status: Literal["ok", "warn", "critical"]
    problems: list[ProblemOut]
    metrics: dict[str, Any] | None
    as_of: datetime | None
    stale: bool
    runway: list[RunwayItemOut]

    @classmethod
    def from_result(
        cls, result: ServerHealthResult, runway_items: list[RunwayItem] | None = None
    ) -> "ServerHealth":
        return cls(
            status=result.status,
            problems=[
                ProblemOut(check=p.check, level=p.level, message=p.message) for p in result.problems
            ],
            metrics=result.metrics,
            as_of=result.as_of,
            stale=result.stale,
            runway=[RunwayItemOut.from_item(i) for i in runway_items or []],
        )


@router.get("/server/health")
def server_health(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> ServerHealth:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    registry: SourceRegistry = request.app.state.registry
    result = get_server_health(repo, settings, clock, registry.all())
    return ServerHealth.from_result(result, runway(repo, settings, clock))


@router.get("/runway")
def get_runway(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> list[RunwayItemOut]:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return [RunwayItemOut.from_item(i) for i in runway(repo, settings, clock)]


@router.get("/data-diet")
def get_data_diet_route(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> DataDietOut:
    clock: Clock = request.app.state.clock
    return DataDietOut.from_result(get_data_diet(repo, clock.now()))
