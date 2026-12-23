from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from homeserver.api.admin_tap import admin_guard
from homeserver.api.dev_activity import get_repo
from homeserver.autopsy_job import load_verdicts
from homeserver.store.repo import Repository

router = APIRouter(dependencies=[Depends(admin_guard)])


class KeyOut(BaseModel):
    kind: str
    name: str
    label: str
    reason: str


class EpicOut(BaseModel):
    epic: int
    title: str
    closed: date
    label: str
    keys: list[KeyOut]


class AutopsyOut(BaseModel):
    verdicts: list[EpicOut]


@router.get("/autopsy")
def autopsy(repo: Annotated[Repository, Depends(get_repo)]) -> AutopsyOut:
    """Stored idea-autopsy verdicts per shipped epic (admin token); empty before the first run."""
    return AutopsyOut(
        verdicts=[
            EpicOut(**{**vars(v), "keys": [KeyOut(**vars(k)) for k in v.keys]})
            for v in load_verdicts(repo)
        ]
    )
