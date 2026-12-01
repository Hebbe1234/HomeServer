import { describe, expect, it } from "vitest";

import { localDay, minutesOf, shouldAutoOpenTriage } from "./triageGate";

const at = (h: number, m = 0) => new Date(2026, 11, 1, h, m);

describe("shouldAutoOpenTriage", () => {
  it("does not open before the set time", () => {
    expect(shouldAutoOpenTriage(at(16, 29), "16:30", 3, null)).toBe(false);
  });
  it("opens at and after the set time while tasks remain", () => {
    expect(shouldAutoOpenTriage(at(16, 30), "16:30", 3, null)).toBe(true);
    expect(shouldAutoOpenTriage(at(21), "16:30", 1, "2026-11-30")).toBe(true);
  });
  it("opens once per day", () => {
    expect(shouldAutoOpenTriage(at(17), "16:30", 3, localDay(at(17)))).toBe(false);
  });
  it("does not open without tasks", () => {
    expect(shouldAutoOpenTriage(at(17), "16:30", 0, null)).toBe(false);
  });
  it("treats a bad time as the default", () => {
    expect(shouldAutoOpenTriage(at(16, 29), "soon", 1, null)).toBe(false);
    expect(shouldAutoOpenTriage(at(16, 30), "25:99", 1, null)).toBe(true);
  });
  it("honours another time", () => {
    expect(shouldAutoOpenTriage(at(18, 59), "19:00", 1, null)).toBe(false);
    expect(shouldAutoOpenTriage(at(19, 0), "19:00", 1, null)).toBe(true);
  });
});

describe("minutesOf", () => {
  it("parses HH:MM and rejects the rest", () => {
    expect(minutesOf("07:05")).toBe(425);
    expect(minutesOf("7:05")).toBe(425);
    expect(minutesOf("24:00")).toBeNull();
    expect(minutesOf("")).toBeNull();
  });
});
