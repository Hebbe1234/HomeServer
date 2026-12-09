import logging
from dataclasses import dataclass
from itertools import product
from typing import Any

import httpx

# Statistics Denmark's Statbank API, table PRIS01 (consumer price index by commodity group).
DATA_URL = "https://api.statbank.dk/v1/data"
TABLE = "PRIS01"
UNIT_INDEX = "100"  # index value
UNIT_YOY = "300"  # percentage change compared to the same month the year before
TIMEOUT_SECONDS = 30.0
ATTRIBUTION = "Source: Statistics Denmark (Statbank, table PRIS01, consumer price index)"

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class InflationFetchError(Exception):
    """Statbank could not be reached or returned an unusable payload."""


@dataclass(frozen=True)
class PricePoint:
    code: str
    label: str
    year: int
    month: int
    index: float | None
    yoy_pct: float | None


def parse_category_map(text: str) -> dict[str, str]:
    """'Food=01;Housing=04' -> {'Food': '01', 'Housing': '04'} (YNAB group -> PRIS01 code)."""
    mapping: dict[str, str] = {}
    for part in text.split(";"):
        if not part.strip():
            continue
        group, sep, code = part.rpartition("=")
        if not sep or not group.strip() or not code.strip():
            raise ValueError(f"bad inflation category entry: {part!r}")
        mapping[group.strip()] = code.strip()
    return mapping


async def fetch_prices(client: httpx.AsyncClient, codes: list[str]) -> list[PricePoint]:
    query = {
        "table": TABLE,
        "format": "JSONSTAT",
        "lang": "en",
        "variables": [
            {"code": "VAREGR", "values": codes},
            {"code": "ENHED", "values": [UNIT_INDEX, UNIT_YOY]},
            {"code": "Tid", "values": ["*"]},
        ],
    }
    try:
        response = await client.post(DATA_URL, json=query)
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPStatusError as exc:
        raise InflationFetchError(
            f"Statbank request failed: HTTP {exc.response.status_code}"
        ) from None
    except httpx.HTTPError as exc:
        raise InflationFetchError(f"Statbank request failed: {type(exc).__name__}") from None
    except ValueError as exc:
        raise InflationFetchError("Statbank returned a non-JSON body") from exc
    return parse_jsonstat(body)


def _categories(dim: Any) -> tuple[list[str], dict[str, str]]:
    try:
        category = dim["category"]
        index = category["index"]
        codes = (
            [str(c) for c in sorted(index, key=index.__getitem__)]
            if isinstance(index, dict)
            else [str(c) for c in index]
        )
        labels = category.get("label") or {}
        return codes, {str(k): str(v) for k, v in labels.items()}
    except (KeyError, TypeError, AttributeError):
        raise InflationFetchError("Statbank dimension is unusable") from None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def parse_jsonstat(body: object) -> list[PricePoint]:
    """JSON-stat (v1) dataset of VAREGR x ENHED x Tid into one point per group and month."""
    try:
        if not isinstance(body, dict):
            raise TypeError
        dataset = body["dataset"]
        ids = [str(i) for i in dataset["dimension"]["id"]]
        values = dataset["value"]
        dims = {i: _categories(dataset["dimension"][i]) for i in ids}
    except (KeyError, TypeError):
        raise InflationFetchError("Statbank payload has an unknown layout") from None
    if not {"VAREGR", "ENHED", "Tid"} <= set(ids) or not isinstance(values, list):
        raise InflationFetchError("Statbank payload lacks the expected dimensions")
    expected = 1
    for i in ids:
        expected *= len(dims[i][0])
    if len(values) != expected:
        raise InflationFetchError("Statbank payload has the wrong number of values")
    cells: dict[tuple[str, str, str], float | None] = {}
    combos = product(*(dims[i][0] for i in ids))
    for combo, value in zip(combos, values, strict=True):
        key = dict(zip(ids, combo, strict=True))
        cells[(key["VAREGR"], key["ENHED"], key["Tid"])] = _number(value)
    labels = dims["VAREGR"][1]
    points: list[PricePoint] = []
    for code in dims["VAREGR"][0]:
        for period in dims["Tid"][0]:
            try:
                year, month = int(period[:4]), int(period.split("M")[1])
            except (ValueError, IndexError):
                raise InflationFetchError(f"Statbank period is unusable: {period!r}") from None
            index = cells.get((code, UNIT_INDEX, period))
            yoy = cells.get((code, UNIT_YOY, period))
            if index is None and yoy is None:
                continue
            points.append(PricePoint(code, labels.get(code, code), year, month, index, yoy))
    return points
