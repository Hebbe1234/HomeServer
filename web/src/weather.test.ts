import { describe, expect, it } from "vitest";

import { conditionWord, WMO_CODES } from "./weather";

describe("conditionWord", () => {
  it("knows every code Open-Meteo can send", () => {
    const codes = [
      0, 1, 2, 3, 45, 48, 51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 71, 73, 75, 77, 80, 81, 82, 85, 86,
      95, 96, 99,
    ];
    for (const code of codes) {
      expect(conditionWord(code), `code ${code}`).not.toBe("Unknown");
    }
    expect(Object.keys(WMO_CODES).map(Number).sort((a, b) => a - b)).toEqual(codes);
  });

  it.each([
    [0, "Clear sky"],
    [3, "Overcast"],
    [61, "Light rain"],
    [75, "Heavy snow"],
    [95, "Thunderstorm"],
  ])("code %i is %s", (code, word) => {
    expect(conditionWord(code)).toBe(word);
  });

  it("says Unknown for a code it does not know, never throws", () => {
    expect(conditionWord(42)).toBe("Unknown");
    expect(conditionWord(-1)).toBe("Unknown");
    expect(conditionWord(Number.NaN)).toBe("Unknown");
  });
});
