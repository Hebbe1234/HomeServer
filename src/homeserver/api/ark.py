from typing import Annotated

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from homeserver.ark import ark_link
from homeserver.core.config import Settings

router = APIRouter()


class ArkLinkOut(BaseModel):
    url: str | None


def build_ark_link(settings: Settings, title: str, lang: str) -> ArkLinkOut:
    return ArkLinkOut(url=ark_link(settings.ark_url, title, lang))


@router.get("/ark/link")
def get_ark_link_route(
    request: Request,
    title: Annotated[str, Query(min_length=1, max_length=200)],
    lang: Annotated[str, Query(pattern="^[a-z]{2,3}$")] = "da",
) -> ArkLinkOut:
    """The local Kiwix article for a title, or `{url: null}` (no match, Kiwix down, Ark off)."""
    return build_ark_link(request.app.state.settings, title, lang)
