from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response

from homeserver.api.films import get_repo, known_series, poster_response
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


@router.get("/series/poster/{tmdb_id}")
def series_poster(
    tmdb_id: int, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> Response:
    """The TMDB poster of a series on the lists, fetched once and kept on disk."""
    return poster_response(
        request,
        tmdb_id,
        f"tmdb-tv-{tmdb_id}.img",
        lambda: known_series(repo, tmdb_id),
        series=True,
    )
