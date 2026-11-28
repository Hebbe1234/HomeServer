"""`homeserver token create|list|revoke`: manage machine tokens (shown once, stored hashed).

Run on the server against the live database, e.g.
`docker compose exec app homeserver token create claude-code --scope read`.
"""

import argparse
import sys
from datetime import timedelta

from sqlalchemy.exc import IntegrityError

from homeserver.core import tokens
from homeserver.core.auth import SCOPE_LABELS, AuthScope
from homeserver.core.clock import Clock, SystemClock
from homeserver.core.config import Settings, get_settings
from homeserver.store.db import OpenRepo, make_engine, make_open_repo

WARNING_DESTRUCTIVE = (
    "warning: this token can delete data and edit history. Prefer read or write:additive."
)


class TokenError(Exception):
    """A readable failure to print and exit non-zero with."""


def create(open_repo: OpenRepo, clock: Clock, name: str, scope: str, days: int | None) -> str:
    try:
        parsed = AuthScope.parse(scope)
        now = clock.now()
        expires = tokens.expiry(now, None if days is None else timedelta(days=days))
    except ValueError as exc:
        raise TokenError(str(exc)) from exc
    new = tokens.generate()
    with open_repo() as repo:
        try:
            repo.create_api_token(
                token_id=new.token_id,
                name=name,
                scope=parsed.label,
                secret_hash=new.secret_hash,
                created_at=now,
                expires_at=expires,
            )
            repo.session.commit()
        except IntegrityError as exc:
            raise TokenError(
                f'a token named "{name}" already exists (names are never reused)'
            ) from exc
    return new.token


def listing(open_repo: OpenRepo, clock: Clock) -> list[str]:
    now = clock.now()
    lines = [f"{'NAME':<24}{'ID':<10}{'SCOPE':<19}{'STATE':<10}{'EXPIRES':<12}LAST USED"]
    with open_repo() as repo:
        for t in repo.list_api_tokens():
            if t.revoked_at is not None:
                state = "revoked"
            elif t.expires_at is not None and t.expires_at <= now:
                state = "expired"
            else:
                state = "active"
            expires = t.expires_at.date().isoformat() if t.expires_at else "never"
            used = t.last_used_at.isoformat(timespec="minutes") if t.last_used_at else "never"
            lines.append(f"{t.name:<24}{t.id:<10}{t.scope:<19}{state:<10}{expires:<12}{used}")
    return lines


def revoke(open_repo: OpenRepo, clock: Clock, name_or_id: str) -> None:
    with open_repo() as repo:
        if not repo.revoke_api_token(name_or_id, clock.now()):
            raise TokenError(f'no active token named or with id "{name_or_id}"')
        repo.session.commit()


def main(
    argv: list[str] | None = None,
    open_repo: OpenRepo | None = None,
    clock: Clock | None = None,
    settings: Settings | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="homeserver token")
    sub = parser.add_subparsers(dest="action", required=True)
    make = sub.add_parser("create", help="create a token; the secret is printed once")
    make.add_argument("name", help="who or what uses it, e.g. claude-code-laptop")
    make.add_argument("--scope", default="read", choices=list(SCOPE_LABELS.values()))
    make.add_argument(
        "--days", type=int, default=None, help="lifetime in days (default 90, max 365)"
    )
    sub.add_parser("list", help="show tokens without secrets")
    gone = sub.add_parser("revoke", help="cut a token off immediately")
    gone.add_argument("name_or_id")
    args = parser.parse_args(argv)
    now: Clock = clock or SystemClock()
    try:
        opener = open_repo or make_open_repo(make_engine((settings or get_settings()).database_url))
        if args.action == "create":
            token = create(opener, now, args.name, args.scope, args.days)
            if args.scope in ("write:destructive", "admin"):
                print(WARNING_DESTRUCTIVE, file=sys.stderr)
            print(f"token for {args.name} ({args.scope}); it is shown only now, store it safely:")
            print(token)
        elif args.action == "list":
            print("\n".join(listing(opener, now)))
        else:
            revoke(opener, now, args.name_or_id)
            print(f"revoked {args.name_or_id}")
    except TokenError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0
