import { describe, expect, it } from "vitest";

import type { Idea } from "./api/admin";
import {
  applyFilters,
  applyOptimistic,
  DECIDED_TTL_MS,
  dropDecided,
  markDecided,
  NO_FILTERS,
  pruneDecided,
  toggleSelected,
  unmarkDecided,
  withLabels,
} from "./adminState";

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

describe("papercut origin", () => {
  it("withLabels follows the papercut label before agent-generated", () => {
    const base = idea(1);
    expect(withLabels(base, ["idea", "agent-generated", "papercut"]).origin).toBe("papercut");
    expect(withLabels(base, ["idea", "agent-generated"]).origin).toBe("agent");
    expect(withLabels(base, ["idea"]).origin).toBe("owner");
  });
  it("filters by the papercut origin", () => {
    const list = [idea(1, { origin: "agent" }), idea(2, { origin: "papercut" })];
    expect(applyFilters(list, { ...NO_FILTERS, origin: "papercut" }).map((i) => i.number)).toEqual([2]);
  });
});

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

describe("applyOptimistic (mirrors what the hub does on GitHub)", () => {
  const agent = idea(1, { origin: "agent", status: "inbox", labels: ["idea", "agent-generated"] });
  const owner = idea(2, { labels: ["idea"] });

  it("approve drops agent-generated, makes it owner-origin and ready", () => {
    const [a] = applyOptimistic([agent], [1], "approve");
    expect(a).toMatchObject({ origin: "owner", status: "ready", labels: ["idea"] });
  });

  it("approve keeps a parked idea parked", () => {
    const parked = idea(3, { origin: "agent", status: "inbox", labels: ["agent-generated", "parked"] });
    expect(applyOptimistic([parked], [3], "approve")[0]).toMatchObject({ status: "parked" });
  });

  it("park sets or clears the label from `enabled`, and toggles when it is omitted", () => {
    expect(applyOptimistic([owner], [2], "park", true)[0]).toMatchObject({ status: "parked", labels: ["idea", "parked"] });
    const parked = applyOptimistic([owner], [2], "park", true);
    expect(applyOptimistic(parked, [2], "park")[0]).toMatchObject({ status: "ready", labels: ["idea"] });
    expect(applyOptimistic([owner], [2], "park")[0]?.status).toBe("parked");
  });

  it("auto-breakdown gives status breakdown (park wins, inbox wins over both)", () => {
    expect(applyOptimistic([owner], [2], "auto-breakdown", true)[0]?.status).toBe("breakdown");
    expect(applyOptimistic([agent], [1], "auto-breakdown", true)[0]?.status).toBe("inbox");
  });

  it("reject removes the ideas; others are untouched", () => {
    expect(applyOptimistic([agent, owner], [1], "reject").map((i) => i.number)).toEqual([2]);
    expect(applyOptimistic([agent, owner], [1], "park", true)[1]).toBe(owner);
  });
});

describe("decided set", () => {
  const list = [idea(1), idea(2), idea(3)];
  it("hides a decided idea inside the TTL and shows it after", () => {
    const d = markDecided(new Map(), [2], 1000);
    expect(dropDecided(list, d, 1000 + DECIDED_TTL_MS - 1).map((i) => i.number)).toEqual([1, 3]);
    expect(dropDecided(list, d, 1000 + DECIDED_TTL_MS).map((i) => i.number)).toEqual([1, 2, 3]);
  });
  it("forgets entries the server list no longer contains", () => {
    const d = markDecided(new Map(), [2, 9], 1000);
    expect([...pruneDecided(d, list, 1500).keys()]).toEqual([2]);
  });
  it("forgets entries older than the TTL", () => {
    const d = markDecided(new Map(), [2], 1000);
    expect(pruneDecided(d, list, 1000 + DECIDED_TTL_MS).size).toBe(0);
  });
  it("unmark makes an idea visible again without mutating", () => {
    const d = markDecided(new Map(), [2], 1000);
    const back = unmarkDecided(d, [2]);
    expect(dropDecided(list, back, 1001)).toHaveLength(3);
    expect(d.has(2)).toBe(true);
  });
});
