import { describe, expect, it } from "vitest";

import type { Idea } from "./api/admin";
import { applyFilters, NO_FILTERS, toggleSelected } from "./adminState";

const idea = (number: number, over: Partial<Idea> = {}): Idea => ({
  number,
  title: `Idea ${number}`,
  url: "",
  labels: [],
  origin: "owner",
  epic: false,
  needs_human: false,
  status: "ready",
  ...over,
});

const LIST = [
  idea(1, { origin: "agent", status: "inbox" }),
  idea(2, { epic: true }),
  idea(3, { needs_human: true, status: "parked" }),
];

describe("applyFilters", () => {
  it("keeps everything with no filters", () => {
    expect(applyFilters(LIST, NO_FILTERS)).toHaveLength(3);
  });
  it("combines filters", () => {
    expect(applyFilters(LIST, { ...NO_FILTERS, origin: "agent" }).map((i) => i.number)).toEqual([1]);
    expect(applyFilters(LIST, { ...NO_FILTERS, epic: true }).map((i) => i.number)).toEqual([2]);
    expect(applyFilters(LIST, { ...NO_FILTERS, needsHuman: true }).map((i) => i.number)).toEqual([3]);
    expect(applyFilters(LIST, { ...NO_FILTERS, status: "parked", needsHuman: true })).toHaveLength(1);
    expect(applyFilters(LIST, { ...NO_FILTERS, status: "inbox", epic: true })).toHaveLength(0);
  });
});

describe("toggleSelected", () => {
  it("adds and removes without mutating", () => {
    const a = new Set<number>();
    const b = toggleSelected(a, 4);
    expect([...b]).toEqual([4]);
    expect(a.size).toBe(0);
    expect(toggleSelected(b, 4).size).toBe(0);
  });
});
