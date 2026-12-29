"""Trip planner helpers: the default packing template and the pure date helpers."""

from datetime import date
from typing import Literal

TripStatus = Literal["upcoming", "under_way", "done"]

# Seeded once when a trip is created with template=true; the owner edits freely afterwards.
DEFAULT_PACKING: tuple[str, ...] = (
    "Passport / ID card",
    "Wallet and bank cards",
    "Phone and charger",
    "Power bank",
    "Travel adapter",
    "Headphones",
    "Medication",
    "Toiletries",
    "Underwear and socks",
    "Clothes for the weather",
    "Rain jacket",
    "Booking confirmations",
)


def days_until(start: date, today: date) -> int:
    """Calendar days from today to the start date (negative once it has started)."""
    return (start - today).days


def status(start: date, end: date, today: date) -> TripStatus:
    if today < start:
        return "upcoming"
    if today > end:
        return "done"
    return "under_way"
