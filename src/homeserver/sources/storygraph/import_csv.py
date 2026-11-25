"""Manual import: python -m homeserver.sources.storygraph.import_csv <path>"""

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

from homeserver.core.config import get_settings
from homeserver.sources.base import Record
from homeserver.sources.storygraph.parser import SOURCE, parse_csv
from homeserver.store.db import make_engine, make_open_repo
from homeserver.store.repo import Repository


def import_records(repo: Repository, records: list[Record], at: datetime) -> int:
    """Upsert the records and mark the source fresh, in one transaction."""
    try:
        for record in records:
            repo.upsert_record(record)
        repo.mark_success(SOURCE, at)
        repo.session.commit()
    except Exception:
        repo.session.rollback()
        raise
    return len(records)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import a StoryGraph library export CSV.")
    parser.add_argument("path", type=Path)
    args = parser.parse_args(argv)
    records = parse_csv(args.path.read_text(encoding="utf-8-sig"))
    open_repo = make_open_repo(make_engine(get_settings().database_url))
    with open_repo() as repo:
        count = import_records(repo, records, datetime.now(UTC))
    print(f"imported {count} books")
    return 0


if __name__ == "__main__":
    sys.exit(main())
