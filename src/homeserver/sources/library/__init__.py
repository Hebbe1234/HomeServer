from homeserver.core.config import Settings
from homeserver.sources.library.client import LibraryClient


def build_library_client(settings: Settings) -> LibraryClient | None:
    """The real website client is added in a later change; until then the source stays off."""
    return None
