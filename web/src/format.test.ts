import { describe, expect, it, vi } from "vitest";

import { formatDate } from "./format";

describe("formatDate", () => {
  it.each([
    ["2026-11-23", { weekday: "Monday", weekdayShort: "Mon", day: "23", month: "November" }],
    ["2026-12-01", { weekday: "Tuesday", weekdayShort: "Tue", day: "1", month: "December" }],
    ["2027-02-28", { weekday: "Sunday", weekdayShort: "Sun", day: "28", month: "February" }],
    ["2028-02-29", { weekday: "Tuesday", weekdayShort: "Tue", day: "29", month: "February" }],
  ])("formats %s", (iso, expected) => {
    expect(formatDate(iso)).toEqual(expected);
  });

  it("does not shift the date with the viewer's time zone", () => {
    vi.stubEnv("TZ", "Pacific/Auckland");
    try {
      expect(formatDate("2026-11-23").day).toBe("23");
    } finally {
      vi.unstubAllEnvs();
    }
  });

  it("returns an empty date for something that is not a date", () => {
    expect(formatDate("nope")).toEqual({ weekday: "", weekdayShort: "", day: "", month: "" });
  });
});
