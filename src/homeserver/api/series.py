from typing import Annotated, Any

from fastapi import APIRouter, Depends

from homeserver.api.films import get_repo
from homeserver.store.repo import Repository

router = APIRouter()


@router.get("/series")
def series(
    repo: Annotated[Repository, Depends(get_repo)], status: str | None = None
) -> list[dict[str, Any]]:
    """The Simkl series lists, by title; `status` is e.g. plantowatch, watching or completed."""
    items = [r.payload for r in repo.list_records("simkl", "series")]
    return sorted(
        (i for i in items if status is None or i["status"] == status),
        key=lambda i: str(i["title"]).lower(),
    )
