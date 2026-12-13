"""`homeserver tap create|list`: make NFC tags; the URL (with its token) is printed once."""

import argparse
import sys

from homeserver.core.config import Settings, get_settings
from homeserver.store.db import OpenRepo, make_engine, make_open_repo
from homeserver.tap import KINDS, TapError, TapRepo


def create(
    open_repo: OpenRepo,
    base_url: str,
    label: str,
    action: str,
    ack_key: str | None,
    minutes: int | None = None,
) -> str:
    with open_repo() as repo:
        tag, token = TapRepo(repo.session).create_tag(label, action, ack_key, minutes)
        repo.session.commit()
    return f"{base_url.rstrip('/')}/tap/{tag.id}?t={token}"


def listing(open_repo: OpenRepo) -> list[str]:
    from sqlalchemy import select

    from homeserver.store.models import TapTagRow

    with open_repo() as repo:
        rows = repo.session.scalars(select(TapTagRow).order_by(TapTagRow.id)).all()
        return [
            f"{r.id:<5}{r.action_kind:<5}{r.ack_key or '-':<24}"
            f"{'on' if r.enabled else 'off':<5}{r.label}"
            for r in rows
        ]


def main(
    argv: list[str] | None = None,
    open_repo: OpenRepo | None = None,
    settings: Settings | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="homeserver tap")
    sub = parser.add_subparsers(dest="action", required=True)
    make = sub.add_parser("create", help="create a tag; its URL is printed once")
    make.add_argument("label")
    make.add_argument("--action", dest="kind", choices=list(KINDS), default="log")
    make.add_argument("--ack-key", default=None, help="nudge key to acknowledge (action ack)")
    make.add_argument("--minutes", type=int, default=None, help="timer length (action timer)")
    make.add_argument(
        "--base-url", default=None, help="public origin, https, e.g. https://hub.example"
    )
    sub.add_parser("list", help="show tags without tokens")
    args = parser.parse_args(argv)
    cfg = settings or get_settings()
    try:
        opener = open_repo or make_open_repo(make_engine(cfg.database_url))
        if args.action == "create":
            base = args.base_url or (f"https://{cfg.public_host}" if cfg.public_host else None)
            if not base:
                raise TapError("pass --base-url (no public_host is configured)")
            print(create(opener, base, args.label, args.kind, args.ack_key, args.minutes))
        else:
            print("\n".join(listing(opener)))
    except TapError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0
