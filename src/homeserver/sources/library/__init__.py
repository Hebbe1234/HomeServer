from homeserver.core.config import Settings
from homeserver.sources.library.client import LibraryClient
from homeserver.sources.library.website_client import WebsiteLibraryClient


def build_library_client(settings: Settings) -> LibraryClient | None:
    """The website client when card and PIN are both set, else None (source stays off)."""
    if settings.library_card is None or settings.library_pin is None:
        return None
    return WebsiteLibraryClient(
        settings.library_card.get_secret_value(), settings.library_pin.get_secret_value()
    )
