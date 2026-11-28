"""Browser sessions: an opaque random cookie value, only its SHA-256 is stored."""

import secrets
from datetime import timedelta

from homeserver.core.tokens import hash_secret

COOKIE = "__Host-hs_session"  # __Host-: Secure, Path=/, no Domain, so no sibling host can set it
IDLE_TIMEOUT = timedelta(hours=12)
ABSOLUTE_LIFETIME = timedelta(days=14)
CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "homeserver"


def new_cookie_value() -> tuple[str, str]:
    """(value for the cookie, hash to store)."""
    value = secrets.token_urlsafe(32)
    return value, hash_secret(value)
