"""Aalborg library branches with coordinates, geocoded once (OpenStreetMap, 2026-12-04).

A small committed table: no geocoding or routing service is called at runtime.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Branch:
    name: str
    lat: float
    lon: float
    aliases: tuple[str, ...] = ()


BRANCHES: tuple[Branch, ...] = (
    Branch("Hovedbiblioteket", 57.04725, 9.92764, ("aalborg hovedbibliotek", "hovedbibliotek")),
    Branch("Nørresundby Bibliotek", 57.05896, 9.92317, ("nørresundby", "norresundby")),
    Branch("Hasseris Bibliotek", 57.03552, 9.88448, ("hasseris",)),
    Branch("Svenstrup Bibliotek", 56.97272, 9.85124, ("svenstrup",)),
    Branch("Storvorde Bibliotek", 57.00160, 10.10151, ("storvorde",)),
)


def find_branch(name: str | None) -> Branch | None:
    """The branch a library's free-text pickup name refers to, or None when unknown."""
    if not name:
        return None
    needle = name.casefold().strip()
    for b in BRANCHES:
        keys = (b.name.casefold(), *b.aliases)
        if needle in keys or any(k in needle for k in keys):
            return b
    return None
