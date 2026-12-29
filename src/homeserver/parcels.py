"""Parcel tracking: the pure status model (aggregator states -> ours).

The vocabulary is 17TRACK's `latest_status.status`, see docs/parcels.md.
"""

PARCEL_STATUSES = (
    "registered",
    "in_transit",
    "out_for_delivery",
    "delivered",
    "exception",
    "unknown",
)

_MAP = {
    "notfound": "registered",
    "inforeceived": "registered",
    "intransit": "in_transit",
    "availableforpickup": "out_for_delivery",
    "outfordelivery": "out_for_delivery",
    "delivered": "delivered",
    "deliveryfailure": "exception",
    "expired": "exception",
    "exception": "exception",
}


def parcel_status(raw: object) -> str:
    """Map an aggregator's main status to one of PARCEL_STATUSES; anything else is `unknown`."""
    if not isinstance(raw, str):
        return "unknown"
    key = raw.strip().lower().replace("_", "").replace(" ", "")
    return _MAP.get(key, "unknown")
