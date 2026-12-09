"""Downsampling policy maths. Pure: the dry-run never deletes and no rollup is executed here."""

KEEP_FOREVER = "keep_forever"
DAILY = "daily"


def estimate_savings(rows: int, groups: int, old_bytes: int) -> int:
    """Bytes freed if `rows` old rows collapsed into `groups` daily rows of average size."""
    if rows <= 0 or groups >= rows:
        return 0
    return round(old_bytes * (rows - groups) / rows)
