"""Machine tokens: `hs_<id>_<secret>`. Only the SHA-256 of the secret is stored."""

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta

PREFIX = "hs_"
DEFAULT_LIFETIME = timedelta(days=90)
MAX_LIFETIME = timedelta(days=365)


@dataclass(frozen=True)
class NewToken:
    """What `create` hands out once: the secret never exists anywhere else."""

    token_id: str
    token: str = field(repr=False)
    secret_hash: str = field(repr=False)


def hash_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def generate() -> NewToken:
    token_id = secrets.token_hex(4)
    secret = secrets.token_urlsafe(32)
    return NewToken(token_id, f"{PREFIX}{token_id}_{secret}", hash_secret(secret))


def parse(token: str) -> tuple[str, str] | None:
    """Split a presented token into (id, secret); None when it is not shaped like ours."""
    if not token.startswith(PREFIX):
        return None
    token_id, sep, secret = token[len(PREFIX) :].partition("_")
    if not sep or not token_id or not secret:
        return None
    return token_id, secret


def matches(secret: str, stored_hash: str) -> bool:
    return hmac.compare_digest(hash_secret(secret), stored_hash)


def expiry(now: datetime, lifetime: timedelta | None) -> datetime:
    life = DEFAULT_LIFETIME if lifetime is None else lifetime
    if life <= timedelta(0) or life > MAX_LIFETIME:
        raise ValueError("token lifetime must be between 1 second and 365 days")
    return now + life
