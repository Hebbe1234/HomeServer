from typing import Annotated

from fastapi import APIRouter, Depends

router = APIRouter()


async def get_db_status() -> str:
    """Report database status; replaced by a real ping once the DB layer exists."""
    return "unknown"


@router.get("/health")
async def health(
    db: Annotated[str, Depends(get_db_status)],
) -> dict[str, str]:
    return {"status": "ok", "db": db}
