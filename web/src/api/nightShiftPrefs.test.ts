import { beforeEach, describe, expect, it } from "vitest";

import type { NightShift } from "./nightShift";
import { applyPrefs, HICCUPS, newKey, readHidden, SHIPPED, setHidden } from "./nightShiftPrefs";

beforeEach(() => localStorage.clear());

const DATA: NightShift = {
  since: "a",
  until: "b",
  shipped: [{ kind: "pr", number: 1, title: "One", at: "x", page: "github" }],
  newRecords: [
    { page: "films", kind: "showing", count: 2 },
    { page: "library", kind: "loan", count: 1 },
  ],
  hiccups: [{ page: "gcal", error: "boom", recovered: false }],
  fieldWarnings: [],
};

describe("night shift prefs", () => {
  it("shows everything by default", () => {
    expect(readHidden().size).toBe(0);
    expect(applyPrefs(DATA, readHidden())).toEqual(DATA);
  });

  it("hides and shows a key, persisted", () => {
    setHidden(SHIPPED, true);
    setHidden(newKey("films"), true);
    expect([...readHidden()].sort()).toEqual(["new:films", "shipped"]);
    setHidden(SHIPPED, false);
    expect([...readHidden()]).toEqual(["new:films"]);
  });

  it("filters the groups that are switched off", () => {
    const out = applyPrefs(DATA, new Set([SHIPPED, HICCUPS, newKey("films")]));
    expect(out.shipped).toEqual([]);
    expect(out.hiccups).toEqual([]);
    expect(out.newRecords).toEqual([{ page: "library", kind: "loan", count: 1 }]);
  });

  it("survives corrupt storage", () => {
    localStorage.setItem("night-shift-hidden", "{nope");
    expect(readHidden().size).toBe(0);
    localStorage.setItem("night-shift-hidden", '{"a":1}');
    expect(readHidden().size).toBe(0);
  });
});
