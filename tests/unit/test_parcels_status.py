import pytest

from homeserver.parcels import PARCEL_STATUSES, parcel_status

# Every main status 17TRACK documents (docs/parcels.md), and where it lands.
DOCUMENTED = {
    "NotFound": "registered",
    "InfoReceived": "registered",
    "InTransit": "in_transit",
    "AvailableForPickup": "out_for_delivery",
    "OutForDelivery": "out_for_delivery",
    "Delivered": "delivered",
    "DeliveryFailure": "exception",
    "Expired": "exception",
    "Exception": "exception",
}


@pytest.mark.parametrize(("raw", "expected"), sorted(DOCUMENTED.items()))
def test_documented_statuses(raw: str, expected: str) -> None:
    assert parcel_status(raw) == expected
    assert expected in PARCEL_STATUSES


def test_case_and_whitespace_are_ignored() -> None:
    assert parcel_status("  intransit ") == "in_transit"
    assert parcel_status("OUT_FOR_DELIVERY") == "out_for_delivery"


@pytest.mark.parametrize("raw", [None, "", "Teleported", 7])
def test_anything_else_is_unknown(raw: object) -> None:
    assert parcel_status(raw) == "unknown"
