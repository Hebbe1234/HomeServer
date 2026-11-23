import { describe, expect, it } from "vitest";

import { formatAge } from "./age";

const NOW = new Date("2026-11-23T18:00:00Z");

describe("formatAge", () => {
  it.each([
    ["2026-11-23T17:59:30Z", "under a minute"],
    ["2026-11-23T17:55:00Z", "5 min"],
    ["2026-11-23T17:15:00Z", "45 min"],
    ["2026-11-23T17:00:00Z", "1 h"],
    ["2026-11-23T15:40:00Z", "2 h"],
    ["2026-11-22T17:00:00Z", "1 day"],
    ["2026-11-20T18:00:00Z", "3 days"],
  ])("%s is %s old", (asOf, expected) => {
    expect(formatAge(asOf, NOW)).toBe(expected);
  });

  it("treats a time in the future as just now", () => {
    expect(formatAge("2026-11-23T18:05:00Z", NOW)).toBe("under a minute");
  });

  it("copes with an unreadable time", () => {
    expect(formatAge("nope", NOW)).toBe("a while");
  });
});
