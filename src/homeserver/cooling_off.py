"""Cooling-off drawer: things the owner wants to buy, parked until a decision day.

Pure rules here (validation, the decision date, the due flag); storage is in the repository.
"""

from datetime import date, timedelta
from urllib.parse import urlparse

NAME_MAX = 120
PRICE_MAX = 1_000_000
LINK_MAX = 2000
OUTCOMES = ("buy", "drop")
ANSWERS = ("buy", "drop", "wait")


class AlreadyDecided(Exception):
    """The item already has an outcome (buy or drop)."""


def format_kr(amount: float) -> str:
    return f"{round(amount):,} kr".replace(",", ".")


def answer_update(
    outcome: str | None, answer: str, today: date, days: int, snoozed: int
) -> dict[str, object]:
    """The column changes for answering an item: buy/drop set the outcome, wait pushes the
    decision day to today + `days` and counts the snooze. Raises AlreadyDecided / ValueError."""
    if answer not in ANSWERS:
        raise ValueError(f"answer must be one of {', '.join(ANSWERS)}")
    if outcome is not None:
        raise AlreadyDecided
    if answer == "wait":
        return {"decide_on": decide_on(today, days), "snoozed_count": snoozed + 1}
    return {"outcome": answer}


def saved_line(this_week: int, total: int) -> str | None:
    """Weekly review row; None when nothing was ever saved."""
    if total <= 0:
        return None
    if this_week > 0:
        return f"Saved by waiting: {format_kr(this_week)} this week, {format_kr(total)} in total"
    return f"Saved by waiting: {format_kr(total)} in total"


def decide_on(added: date, days: int) -> date:
    return added + timedelta(days=days)


def is_due(decide: date, outcome: str | None, today: date) -> bool:
    """An open item is due on its decision day and stays due until it is answered."""
    return outcome is None and today >= decide


def validate_item(name: str, price: int, link: str | None) -> tuple[str, int, str | None]:
    """Return the cleaned (name, price, link) or raise ValueError saying what is wrong."""
    name = name.strip()
    if not name:
        raise ValueError("name must not be empty")
    if len(name) > NAME_MAX:
        raise ValueError(f"name must be at most {NAME_MAX} characters")
    if not 0 <= price <= PRICE_MAX:
        raise ValueError(f"price must be between 0 and {PRICE_MAX} kr")
    clean_link = (link or "").strip() or None
    if clean_link is not None:
        if len(clean_link) > LINK_MAX:
            raise ValueError(f"link must be at most {LINK_MAX} characters")
        parsed = urlparse(clean_link)
        if parsed.scheme not in ("http", "https") or not parsed.netloc or " " in clean_link:
            raise ValueError("link must be an http or https URL")
    return name, price, clean_link
