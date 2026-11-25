import { describe, expect, it } from "vitest";

import { isDueSoon } from "./libraryDue";

describe("isDueSoon", () => {
  const today = "2026-11-24";
  it.each([
    ["2026-11-24", true],
    ["2026-12-01", true],
    ["2026-12-02", false],
    ["2026-11-20", true],
  ])("due %s -> %s", (due, expected) => {
    expect(isDueSoon(due, today)).toBe(expected);
  });
});
