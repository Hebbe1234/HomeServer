from datetime import date


def watch_key(title: str, year: int | None, watched: date) -> str:
    """Stable external_id of one watch, shared by the RSS source and the CSV importer.

    The RSS guid (`letterboxd-review-N`) and the diary.csv `Letterboxd URI` (a `boxd.it` short
    link) never overlap, so neither can identify the same watch in the other. Title, year and
    watched date are present in both, so they form the shared key. Two watches of the same film
    on one day collapse into one record.
    """
    return f"film:{' '.join(title.lower().split())}|{year if year is not None else ''}|{watched}"


def watchlist_key(title: str, year: int | None) -> str:
    """Stable external_id of one watchlist film (title and year; the add date may change)."""
    return f"watchlist:{' '.join(title.lower().split())}|{year if year is not None else ''}"
