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

describe("addDays", () => {
  it("moves a plain date across month and year ends", async () => {
    const { addDays } = await import("./format");
    expect(addDays("2026-11-23", 1)).toBe("2026-11-24");
    expect(addDays("2026-11-30", 1)).toBe("2026-12-01");
    expect(addDays("2026-12-31", 13)).toBe("2027-01-13");
    expect(addDays("2026-03-28", 2)).toBe("2026-03-30"); // across the DST change
  });
});
