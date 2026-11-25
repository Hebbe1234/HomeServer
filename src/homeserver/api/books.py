from collections.abc import Iterator
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import BookResult, BooksResult, get_books
from homeserver.store.repo import Repository

router = APIRouter()


class BookOut(BaseModel):
    title: str
    authors: list[str]
    rating: float | None
    finished: date | None

    @classmethod
    def from_result(cls, book: BookResult) -> "BookOut":
        return cls(**vars(book))


class Books(BaseModel):
    currently_reading: list[BookOut]
    recently_finished: list[BookOut]
    average_rating: float | None
    as_of: datetime

    @classmethod
    def from_result(cls, result: BooksResult) -> "Books":
        return cls(
            currently_reading=[BookOut.from_result(b) for b in result.currently_reading],
            recently_finished=[BookOut.from_result(b) for b in result.recently_finished],
            average_rating=result.average_rating,
            as_of=result.as_of,
        )


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.get("/books")
def books(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    days: Annotated[int, Query(ge=1, le=3650)] = 90,
) -> Books:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_books(repo, settings, clock, days)
    if result is None:
        raise HTTPException(status_code=404, detail="no book data yet")
    return Books.from_result(result)
