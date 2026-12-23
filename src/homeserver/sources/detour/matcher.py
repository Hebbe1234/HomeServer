"""Pure place-name matching for the detour price (#1553): payees and task text, no I/O."""

import re
from collections.abc import Iterable

_NON_WORD = re.compile(r"[^\w\s]", re.UNICODE)


def normalise_payee(payee: str) -> str:
    """ "NETTO 1234 AARHUS" -> "netto": lower case, no punctuation, cut at the first number.

    Store numbers and everything after them (usually the town) are not part of the brand.
    """
    words: list[str] = []
    for word in _NON_WORD.sub(" ", payee.lower()).split():
        if any(ch.isdigit() for ch in word):
            break
        words.append(word)
    return " ".join(words)


def find_place(task_text: str, known: Iterable[str]) -> str | None:
    """The longest known place name that appears as whole words in the task text, else None."""
    text = " ".join(_NON_WORD.sub(" ", task_text.lower()).split())
    best: str | None = None
    for name in known:
        if not name:
            continue
        if re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text) and (
            best is None or len(name) > len(best)
        ):
            best = name
    return best
