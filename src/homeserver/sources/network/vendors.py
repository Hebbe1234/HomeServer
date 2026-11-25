"""Offline MAC-prefix (OUI) lookup: no external service, a small table kept in the repo."""

PRIVATE = "Private (randomised address)"

_OUI = {
    "B8:27:EB": "Raspberry Pi",
    "DC:A6:32": "Raspberry Pi",
    "E4:5F:01": "Raspberry Pi",
    "3C:5A:B4": "Google",
    "F4:F5:D8": "Google",
    "00:50:56": "VMware",
    "08:00:27": "VirtualBox",
}


def vendor_for(mac: str) -> str | None:
    """Vendor name for a MAC, `PRIVATE` for locally administered (randomised) ones, else None."""
    mac = mac.upper()
    if int(mac[:2], 16) & 0x02:  # locally administered bit: phones randomise their Wi-Fi address
        return PRIVATE
    return _OUI.get(mac[:8])
