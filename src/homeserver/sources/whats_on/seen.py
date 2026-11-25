import re
import unicodedata
from collections.abc import Iterable

_FOLD = str.maketrans({"ø": "o", "æ": "ae", "ß": "ss", "đ": "d", "ł": "l"})

# Cinema titles often carry a version suffix the diary does not have.
_SUFFIX = re.compile(r"\b(?:(?:dansk|eng|engelsk)\s*tale|3d|2d|imax)\b")


def normalize_title(title: str) -> str:
    """Lower case, no diacritics, punctuation or version words: 'Amélie (3D)' -> 'amelie'."""
    folded = unicodedata.normalize("NFKD", title.casefold().translate(_FOLD))
    plain = "".join(c for c in folded if not unicodedata.combining(c))
    plain = _SUFFIX.sub(" ", re.sub(r"[^a-z0-9]+", " ", plain))
    return " ".join(plain.split())


class SeenFilms:
    """Best-effort match of a showing against the Letterboxd diary by title and year.

    A title matches when exactly one diary year exists for it, or when the showing's year is
    known and appears among them. A showing without a year whose title was logged under several
    years is ambiguous and counts as unseen, as does a year mismatch (a remake). It only sets a
    flag: it never removes anything.
    """

    def __init__(self, watched: Iterable[tuple[str, int | None]]) -> None:
        self._years: dict[str, set[int | None]] = {}
        for title, year in watched:
            key = normalize_title(title)
            if key:
                self._years.setdefault(key, set()).add(year)

    def seen(self, title: str, year: int | None) -> bool:
        years = self._years.get(normalize_title(title))
        if not years:
            return False
        if year is None:
            return len(years) == 1
        return year in years or None in years
