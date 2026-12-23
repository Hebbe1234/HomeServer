from homeserver.detour_today import DetourStop, detour_line


def test_no_detours_no_line() -> None:
    assert detour_line([]) is None


def test_best_detour_with_errands_in_one_stop() -> None:
    stops = [
        DetourStop("Netto", ["Batterier", "Mælk"], 3.2, ["Netto", "Apotek"]),
        DetourStop("Apotek", ["Creme", "Plaster"], 3.4, ["Netto", "Apotek"]),
        DetourStop("Matas", ["Shampoo"], 5.0, ["Matas"]),
    ]
    assert detour_line(stops) == "Detour: Netto +3 min on the drive home, 4 errands in one stop."


def test_single_errand_is_singular() -> None:
    line = detour_line([DetourStop("Posthus", ["Pakke"], 0.4, ["Posthus"])])
    assert line == "Detour: Posthus +0 min on the drive home, 1 errand in one stop."
