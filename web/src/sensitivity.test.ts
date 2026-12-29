import { describe, expect, it } from "vitest";

import type { DayItem } from "./api/today";
import { guestPlan, isPrivateCard, isPrivateItem, SENSITIVITY } from "./sensitivity";

const base: DayItem = {
  kind: "event",
  id: "a",
  title: "Lunch",
  group: "timed",
  start: "2026-12-12T12:00:00+01:00",
  end: null,
  priority: null,
  state: "upcoming",
};

describe("sensitivity list", () => {
  it.each(["birthday", "budget", "runway", "wish", "garmin", "checkin", "welfare", "search", "storygraph-shelf"])(
    "%s is private",
    (id) => expect(isPrivateCard(id)).toBe(true),
  );

  it.each(["weather", "price", "commute", "library", "unknown-card"])("%s is not private", (id) =>
    expect(isPrivateCard(id)).toBe(false),
  );

  it("only knows the two values", () => {
    for (const value of Object.values(SENSITIVITY)) expect(["private", "public"]).toContain(value);
  });
});

describe("guestPlan", () => {
  it("keeps upcoming and current events only", () => {
    const items: DayItem[] = [
      base,
      { ...base, id: "b", title: "Done", state: "ended" },
      { ...base, id: "c", title: "Now", state: "current" },
      { ...base, id: "d", kind: "task", title: "Pay bill" },
    ];
    expect(guestPlan(items).map((i) => i.id)).toEqual(["a", "c"]);
  });

  it("drops events marked privat, in any case", () => {
    const items = [base, { ...base, id: "p", title: "Læge (Privat)" }];
    expect(isPrivateItem(items[1]!)).toBe(true);
    expect(guestPlan(items).map((i) => i.id)).toEqual(["a"]);
  });
});
