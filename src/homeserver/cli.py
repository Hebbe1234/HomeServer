"""The `homeserver` command: dispatches to the `cast`, `token` and `backfill-calendar` groups."""

import sys

from homeserver import cast_cli, token_cli
from homeserver.sources.gcal import backfill

USAGE = "usage: homeserver {cast,token,backfill-calendar} ..."


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] == "token":
        return token_cli.main(args[1:])
    if args and args[0] == "backfill-calendar":
        return backfill.main(args[1:])
    if args and args[0] == "cast":
        return cast_cli.main(args)
    print(USAGE, file=sys.stderr)
    return 2


def entrypoint() -> None:
    sys.exit(main())
