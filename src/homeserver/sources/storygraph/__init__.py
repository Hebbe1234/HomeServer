import httpx

from homeserver.core.config import Settings
from homeserver.sources.storygraph.lists import StoryGraphClient


def build_storygraph_client(settings: Settings) -> StoryGraphClient | None:
    """The list-page client when cookie and username are both set, else None (source stays off)."""
    if settings.storygraph_cookie is None or settings.storygraph_username is None:
        return None
    return StoryGraphClient(
        settings.storygraph_cookie.get_secret_value(),
        settings.storygraph_username,
        httpx.AsyncClient(),
    )
